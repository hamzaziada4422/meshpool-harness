#!/usr/bin/env python3
"""modelmap: understand, edit safely and restyle any Excel model (yours, a client's, a company template).

Commands
  map      MODEL.xlsx [-o MAP.md]
           The whole workbook on one page: what each sheet does, where inputs, timeline, calculations and
           outputs sit, how sheets feed each other, key outputs and the inputs that drive them, named ranges,
           scenario switches (data validation lists), conditional formatting, color conventions, circular
           references, external links and errors.
  trace    MODEL.xlsx "Sheet!C10" [--down] [--depth N]
           Precedents (what this cell is built from) or, with --down, dependents (what it feeds), as a tree
           with each cell's row label, period, value and formula. It goes down to the typed inputs, or says where it
           stopped, and names what it can't follow.
  whatif   MODEL.xlsx --set "Inputs!C8=0.12" [--set ...] [--watch "Summary!B6,Summary!B9"] [-o OUT.xlsx]
           Change inputs in a copy, recalculate both, and report every value that moved: counts per sheet,
           the largest moves with labels, watched cells, the Checks flag, and any new errors.
  diff     OLD.xlsx NEW.xlsx [--values]
           What changed between two versions: sheets added or removed, formulas changed, formulas replaced by
           typed numbers (the commonest silent damage), inputs changed, and with --values the outputs that moved.
  style    TEMPLATE.xlsx -o STYLE.json
           Read a company workbook's look: font, title and header styles, input and link colors, number
           formats by kind, gridlines, column widths, tab colors, conditional formatting kinds.
  restyle  MODEL.xlsx --style STYLE.json -o OUT.xlsx
           Apply that look by cell role (title, header, input, formula, link, total) without touching any
           formula or value. Then run modelaudit.py with --input-color and --link-color from STYLE.json.

Values come from a LibreOffice recalculation (the xlsx skill's recalc.py, found through --recalc, the
XLSX_RECALC environment variable, the kit's third_party folder, or /mnt/skills/public/xlsx/scripts).
"""
import argparse, atexit, json, os, re, shutil, subprocess, sys, tempfile
from collections import Counter, defaultdict, deque
import kitenv
kitenv.need("openpyxl")
kitenv.use_soffice()

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import coordinate_to_tuple
from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".."))
if APP not in sys.path:
    sys.path.append(APP)                    # the graph of a workbook is the app's own

from engines.sheets.graph import Book as Graph
from engines.sheets.trace import key_of
YEAR = re.compile(r"^(FY)?\s?'?(19|20)\d\d\s?[AEFBP]?$|^(19|20)\d\d[AEFBP]?$|^[AEFB]\s?(19|20)\d\d$", re.I)
KEY_OUTPUT = re.compile(r"enterprise value|equity value|value per share|per share|price target|target price|\birr\b|moic|"
                        r"\bnpv\b|\bwacc\b|upside|all checks|net debt|terminal value|implied|ev\s*/\s*ebitda", re.I)
ERR = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!")


# ---------------------------------------------------------------- recalculation
def recalc_script(arg=None):
    for p in (arg, os.environ.get("XLSX_RECALC"), os.path.join(HERE, "..", "third_party", "xlsx", "recalc.py"),
              "/mnt/skills/public/xlsx/scripts/recalc.py"):
        if p and os.path.exists(p):
            return p
    return None


def _scratch(prefix):
    """A folder for copies of the user's workbook, gone when this script ends: before, each run left one behind."""
    d = tempfile.mkdtemp(prefix=prefix)
    atexit.register(shutil.rmtree, d, True)
    return d


def recalculated_copy(path, script):
    """A recalculated copy of path (the original is never touched). Returns the copy's path, or None."""
    if not script:
        return None
    tmp = _scratch("mm-")
    p = os.path.join(tmp, os.path.basename(path))
    shutil.copy(path, p)
    out = subprocess.run([sys.executable, script, p, "180"], capture_output=True, text=True)
    return p if os.path.exists(p) and "{" in out.stdout else None


# ---------------------------------------------------------------- workbook model
def qsheet(name):
    return f"'{name}'" if re.search(r"[^A-Za-z0-9_]", name) else name


def norm(sheet, coord):
    return f"{sheet}!{coord.replace('$', '')}"


def split_key(key):
    """("Go! plan", "B2") of "Go! plan!B2": a sheet's name can hold an exclamation mark, a cell can't."""
    sh, _, co = key.rpartition("!")
    return sh, co


def cell_key(text, wb):
    """The key of a cell as a person or a formula writes it ('Q1''s P&L'!$B$2, Model!B2), or an end with one sentence."""
    got = key_of(text, wb.sheetnames)
    if got is None:
        sys.exit(f"{text} is not a cell of this workbook. Its sheets: {', '.join(wb.sheetnames[:40])}")
    return norm(*got)


def opened(path, **kw):
    try:
        return load_workbook(path, **kw)
    except Exception as e:  # noqa: BLE001 - one sentence instead of a traceback
        sys.exit(f"{os.path.basename(path)} can't be opened here as an Excel workbook ({type(e).__name__}). It may be damaged, locked with a password, or not an .xlsx or .xlsm file.")


class Book:
    """The workbook and its graph (engines.sheets.graph), the one reader of formulas in the app: what a table, a name, a whole column or an
    array formula reads is found there, for the map and the trace as for the audit."""

    def __init__(self, path, script=None, values=True, map_=True):
        self.path = path
        self.wb = opened(path)
        vpath = recalculated_copy(path, script) if values else None
        self.vwb = load_workbook(vpath, data_only=True) if vpath else None
        saved = opened(path, data_only=True) if values and self.vwb is None else None
        self.graph = Graph(self.wb, self.vwb or saved, limit=10 ** 9)
        self.names = {n: d.attr_text for n, d in self.wb.defined_names.items()}
        self.prec, self.dep = {}, defaultdict(set)
        self.ext_links = set()
        for x in self.graph.formulas if map_ else ():
            key = norm(x.sheet, x.at)
            self.prec[key] = refs = [norm(y.sheet, y.at) for y in self.graph.reads(x)]
            self.ext_links.update(self.graph.names.file(n[1]) for n in x.refs if "[" in n[1])
            for r in refs:
                self.dep[r].add(key)

    def typed(self, c):
        """A cell that holds a figure somebody typed: the cells an array formula or a data table fills look the same in the file."""
        return kind(c) == "number" and (c.parent.title, c.row, c.column) not in self.graph.areas

    def formula(self, key):
        x = self.graph.cells.get((split_key(key)[0], *coordinate_to_tuple(split_key(key)[1])))
        return x.f if x is not None else None

    def cell(self, key):
        sh, co = split_key(key)
        return self.wb[sh][co]

    def value(self, key):
        sh, co = split_key(key)
        if self.vwb is None:
            v = self.wb[sh][co].value
            return None if isinstance(v, str) and v.startswith("=") else v
        return self.vwb[sh][co].value

    # labels: the text at the left of the row, and the header above the column
    def row_label(self, sh, row, upto_col=None):
        ws = self.wb[sh]
        lim = min((upto_col or ws.max_column) - 1, 6) or 1
        for c in range(1, lim + 1):
            v = ws.cell(row, c).value
            if isinstance(v, str) and v.strip() and not v.startswith("="):
                return v.strip()
        return ""

    def timeline(self, sh):
        """(row, {col: label}) of the first row with three or more year-like headers, or (None, {})."""
        ws = self.wb[sh]
        for r in range(1, min(ws.max_row, 30) + 1):
            hits = {}
            for c in range(1, ws.max_column + 1):
                v = ws.cell(r, c).value
                vv = self.value(f"{sh}!{get_column_letter(c)}{r}") if isinstance(v, str) and v.startswith("=") else v
                s = str(int(vv)) if isinstance(vv, (int, float)) and float(vv).is_integer() else str(vv or "").strip()
                if YEAR.match(s):
                    hits[c] = s
            if len(hits) >= 3:
                return r, hits
        return None, {}

    def describe(self, key):
        sh, co = split_key(key)
        c = self.wb[sh][co]
        lab = self.row_label(sh, c.row, c.column)
        tr, hdr = self.timeline(sh)
        col = hdr.get(c.column, "")
        return " / ".join(x for x in (lab, col) if x)


def kind(cell):
    v = cell.value
    if isinstance(v, (ArrayFormula, DataTableFormula)):
        return "formula"
    if isinstance(v, str) and v.startswith("="):
        body = v[1:].strip()
        if re.fullmatch(r"(?:'[^']+'|[A-Za-z_][\w. ]*)!\$?[A-Z]{1,3}\$?\d+", body):
            return "link"
        return "formula"
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return "number"
    if isinstance(v, str) and v.strip():
        return "text"
    return None


def _hex(v, default):
    """A 6-digit hex colour, else the default: a template cell coloured from the theme has no RGB value, and a style file
    holding the word "theme" made restyle fail."""
    return v.upper() if isinstance(v, str) and re.fullmatch(r"[0-9A-Fa-f]{6}", v) else default


def font_rgb(cell):
    c = cell.font.color if cell.font else None
    if c is None or c.type != "rgb" or not isinstance(c.rgb, str):
        return "theme" if c is not None and c.type == "theme" else "000000"
    return c.rgb[-6:].upper()


def fill_rgb(cell):
    f = cell.fill
    if f is None or f.fill_type != "solid" or f.fgColor is None or f.fgColor.type != "rgb":
        return None
    return f.fgColor.rgb[-6:].upper()


# ---------------------------------------------------------------- map
def sccs(nodes, edges):
    """Strongly connected components with more than one node, or a self-loop: circular references."""
    index, low, stack, on, out, i = {}, {}, [], set(), [], [0]
    sys.setrecursionlimit(1000000)

    def strong(v):
        index[v] = low[v] = i[0]; i[0] += 1; stack.append(v); on.add(v)
        for w in edges.get(v, ()):
            if w not in edges and w not in index:
                continue
            if w not in index:
                strong(w); low[v] = min(low[v], low[w])
            elif w in on:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop(); on.discard(w); comp.append(w)
                if w == v:
                    break
            if len(comp) > 1 or v in edges.get(v, ()):
                out.append(comp)
    for v in nodes:
        if v not in index:
            strong(v)
    return out


def cmd_map(a):
    B = Book(a.model, recalc_script(a.recalc))
    L = []
    w = L.append
    w(f"# Workbook map: {os.path.basename(a.model)}\n")
    w("Read this before editing. Roles are inferred from content: check them against the sheet names and titles.\n")
    flows = Counter()
    for k, refs in B.prec.items():
        s = split_key(k)[0]
        for r in refs:
            t = split_key(r)[0]
            if t != s:
                flows[(t, s)] += 1
    w("## Sheets\n")
    w("| # | Sheet | Role | Used range | Inputs (typed numbers feeding formulas) | Formulas | Links in from | Timeline |")
    w("| --- | --- | --- | --- | --- | --- | --- | --- |")
    inputs_by_sheet, colors = {}, defaultdict(Counter)
    for n, ws in enumerate(B.wb.worksheets, 1):
        cnt = Counter(); ins = []
        for row in ws.iter_rows():
            for c in row:
                k = kind(c)
                if not k:
                    continue
                cnt[k] += 1
                key = norm(ws.title, c.coordinate)
                if key in B.dep and B.typed(c):
                    ins.append(c)
                    colors["input"][font_rgb(c)] += 1
                elif k == "formula":
                    colors["formula"][font_rgb(c)] += 1
                elif k == "link":
                    colors["link"][font_rgb(c)] += 1
        inputs_by_sheet[ws.title] = ins
        tr, hdr = B.timeline(ws.title)
        tl = f"row {tr}: {list(hdr.values())[0]} to {list(hdr.values())[-1]} ({len(hdr)} columns)" if tr else "-"
        name = ws.title.lower()
        role = ("checks" if "check" in name else "inputs / assumptions" if len(ins) > cnt["formula"] + cnt["link"] and len(ins) >= 3
                else "summary / output" if cnt["link"] > cnt["formula"] and cnt["link"] >= 3
                else "calculation" if cnt["formula"] >= 10 else "data / notes" if cnt["number"] >= 10 else "text / notes")
        src = ", ".join(f"{t} ({n_})" for (t, s), n_ in flows.most_common() if s == ws.title)
        w(f"| {n} | {ws.title} | {role} | {ws.dimensions} | {len(ins)} | {cnt['formula'] + cnt['link']} | {src or '-'} | {tl} |")
    w("\n## How the sheets feed each other\n")
    w("Each line is `source -> user (number of references)`. Inputs should flow one way: assumptions -> calculations -> outputs.\n")
    w("```")
    for (t, s), n_ in flows.most_common():
        w(f"{t} -> {s} ({n_})")
    w("```")
    back = [(t, s) for (t, s) in flows if (s, t) in flows and t < s]
    if back:
        w("\nTwo-way links (each sheet reads the other; fine for statements, a smell elsewhere): " + ", ".join(f"{t} <-> {s}" for t, s in back))
    w("\n## Key outputs\n")
    w("Formula cells that feed nothing else, or whose label reads like a headline output. Values after recalculation.\n")
    w("| Cell | Label | Value | Formula |")
    w("| --- | --- | --- | --- |")
    outs = []
    for k in B.prec:
        lab = B.describe(k)
        if KEY_OUTPUT.search(lab) or (not B.dep.get(k) and B.wb[split_key(k)[0]].sheet_state == "visible" and lab):
            outs.append((0 if KEY_OUTPUT.search(lab) else 1, k, lab, B.formula(k)))
    outs.sort(key=lambda t: (t[0], B.wb.sheetnames.index(split_key(t[1])[0])))
    for _, k, lab, f_ in outs[: a.top]:
        v = B.value(k)
        w(f"| {k} | {lab[:60]} | {fmt(v)} | `{str(f_)[:70]}` |")
    w("\n## Inputs that drive the most\n")
    w("Typed numbers ranked by how many formula cells depend on them, directly or through other cells.\n")
    w("| Cell | Label | Value | Dependents | Font color |")
    w("| --- | --- | --- | --- | --- |")
    reach = []
    for sh, ins in inputs_by_sheet.items():
        for c in ins:
            k = norm(sh, c.coordinate)
            reach.append((len(downstream(B, k, limit=20000)), k, c))
    reach.sort(key=lambda t: -t[0])
    for n_, k, c in reach[: a.top]:
        w(f"| {k} | {B.describe(k)[:60]} | {fmt(c.value)} | {n_} | {font_rgb(c)} |")
    w("\n## Conventions found\n")
    for role in ("input", "formula", "link"):
        if colors[role]:
            w(f"- {role} font colors: " + ", ".join(f"{col} ({n_})" for col, n_ in colors[role].most_common(4)))
    w("\nWhen editing, follow these conventions, not your own: the workbook's style wins.\n")
    w("## Scenario switches and lists (data validation)\n")
    any_dv = False
    for ws in B.wb.worksheets:
        for dv in ws.data_validations.dataValidation:
            any_dv = True
            w(f"- {ws.title}!{dv.sqref}: {dv.type} {dv.formula1 or ''}".rstrip())
    if not any_dv:
        w("- none. A scenario selector typed without validation accepts any value: check the Checks sheet guards it.")
    w("\n## Conditional formatting\n")
    any_cf = False
    for ws in B.wb.worksheets:
        for rng in ws.conditional_formatting:
            for r in rng.rules:
                any_cf = True
                extra = f" {r.operator} {r.formula}" if getattr(r, "operator", None) else (f" {r.formula}" if r.formula else "")
                bad = " BROKEN (#REF!)" if r.formula and any("#REF!" in str(x) for x in r.formula) else ""
                w(f"- {ws.title}!{rng.sqref}: {r.type}{extra}{bad}")
    if not any_cf:
        w("- none")
    w("\n## Named ranges\n")
    for n, d in B.names.items():
        w(f"- {n} = {d}")
    if not B.names:
        w("- none")
    w("\n## Problems\n")
    cyc = sccs(list(B.prec), {k: v for k, v in B.prec.items()})
    w(f"- Circular references: {len(cyc)}" + ("".join(f"\n  - {' -> '.join(sorted(c)[:6])}{' ...' if len(c) > 6 else ''}" for c in cyc[:5])))
    w(f"- Links to other workbooks: {', '.join(sorted(B.ext_links)) or 'none'}")
    errs = []
    if B.vwb is not None:
        for ws in B.vwb.worksheets:
            for row in ws.iter_rows():
                for c in row:
                    if isinstance(c.value, str) and c.value in ERR:
                        errs.append(f"{ws.title}!{c.coordinate} {c.value}")
        w(f"- Formula errors after recalculation: {len(errs)}" + (" (" + ", ".join(errs[:12]) + ")" if errs else ""))
    else:
        w("- Values not recalculated (no recalc.py found): outputs above show no values")
    hidden = [ws.title for ws in B.wb.worksheets if ws.sheet_state != "visible"]
    w(f"- Hidden sheets: {', '.join(hidden) or 'none'}")
    text = "\n".join(L) + "\n"
    if a.o:
        open(a.o, "w").write(text); print(f"map written: {a.o}")
    else:
        print(text)


def downstream(B, key, limit=5000):
    seen, q = set(), deque([key])
    while q and len(seen) < limit:
        k = q.popleft()
        for d in B.dep.get(k, ()):
            if d not in seen:
                seen.add(d); q.append(d)
    return seen


def fmt(v):
    if isinstance(v, float):
        return f"{v:,.4f}" if abs(v) < 10 else f"{v:,.1f}"
    return "" if v is None else str(v)


# ---------------------------------------------------------------- trace
def cmd_trace(a):
    from engines.sheets.trace import trace
    B = Book(a.model, recalc_script(a.recalc), map_=False)
    text, ok = trace(B.graph, a.cell, a.down, a.depth, a.width)
    if not ok:
        sys.exit(text)
    if B.vwb is None:
        text += "\n\nThe workbook could not be recalculated here: the values are those it was saved with."
    print(text)


# ---------------------------------------------------------------- what-if
def numeric_values(wb):
    out = {}
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, (int, float)) and not isinstance(c.value, bool):
                    out[f"{ws.title}!{c.coordinate}"] = float(c.value)
                elif isinstance(c.value, str) and c.value in ERR:
                    out[f"{ws.title}!{c.coordinate}"] = c.value
    return out


def checks_flag(vwb):
    for ws in vwb.worksheets:
        if "check" in ws.title.lower():
            for row in ws.iter_rows():
                for c in row:
                    if isinstance(c.value, str) and re.search(r"all checks|overall", c.value, re.I):
                        for x in row[c.column:]:
                            if isinstance(x.value, (int, float)):
                                return x.value
    return None


def cmd_whatif(a):
    script = recalc_script(a.recalc)
    if not script:
        sys.exit("whatif needs recalc.py (set XLSX_RECALC)")
    tmp = _scratch("wi-")
    new = os.path.join(tmp, "changed_" + os.path.basename(a.model))
    wb = opened(a.model)
    for s in a.set:
        m = re.fullmatch(r"(?s)(.*?\$?[A-Za-z]{1,3}\$?\d+)\s*=(.*)", s)
        if not m:
            sys.exit(f"{s}: write a change as Sheet!B2=0.12")
        ref, val = m[1].strip(), m[2]
        sh, co = split_key(cell_key(ref, wb))
        c = wb[sh][co]
        if kind(c) in ("formula", "link"):
            print(f"WARNING {ref} holds a formula ({getattr(c.value, 'text', c.value)}); overwriting it with a number breaks the model's logic. "
                  "Change the input it is built from instead (trace it).")
        try:
            v = float(val) if re.fullmatch(r"-?\d+(\.\d+)?(e-?\d+)?", val.strip()) else val
        except ValueError:
            v = val
        print(f"set {ref}: {c.value} -> {v}")
        c.value = v
    wb.save(new)
    before = load_workbook(recalculated_copy(a.model, script), data_only=True)
    after = load_workbook(recalculated_copy(new, script), data_only=True)
    vb, va = numeric_values(before), numeric_values(after)
    B = Book(a.model, None, values=False)
    moved = []
    for k in set(vb) | set(va):
        x, y = vb.get(k), va.get(k)
        if x == y:
            continue
        if isinstance(x, float) and isinstance(y, float) and abs(x - y) <= 1e-9 * max(1, abs(x)):
            continue
        moved.append(k)
    per = Counter(split_key(k)[0] for k in moved)
    print(f"\n{len(moved)} cells changed: " + ", ".join(f"{s} {n}" for s, n in per.most_common()))
    new_err = [k for k in moved if isinstance(va.get(k), str)]
    if new_err:
        print("NEW ERRORS: " + ", ".join(f"{k} {va[k]}" for k in new_err[:20]))

    def rel(k):
        x, y = vb.get(k), va.get(k)
        if isinstance(x, float) and isinstance(y, float):
            return abs(y - x) / max(abs(x), 1e-9)
        return 9e9
    print("\nLargest relative moves:")
    for k in sorted(moved, key=rel, reverse=True)[: a.top]:
        x, y = vb.get(k), va.get(k)
        pct = f"{(y - x) / x:+.1%}" if isinstance(x, float) and isinstance(y, float) and x else ""
        print(f"  {k:22} {B.describe(k)[:48]:48} {fmt(x):>16} -> {fmt(y):>16} {pct}")
    if a.watch:
        print("\nWatched:")
        for k in re.findall(r"\s*(.+?\$?[A-Za-z]{1,3}\$?\d+)\s*(?:,|$)", a.watch):
            k = cell_key(k, wb)
            x, y = vb.get(k), va.get(k)
            print(f"  {k:22} {B.describe(k)[:48]:48} {fmt(x):>16} -> {fmt(y):>16}")
    fb, fa = checks_flag(before), checks_flag(after)
    if fb is not None or fa is not None:
        print(f"\nChecks flag: {fb} -> {fa}" + ("   CHECKS NOW FAIL" if fa == 0 and fb != 0 else ""))
    if a.o:
        shutil.copy(new, a.o); print(f"\nchanged workbook written: {a.o} (formulas only; recalculate before reading values)")


# ---------------------------------------------------------------- diff
def cmd_diff(a):
    A_, B_ = opened(a.old), opened(a.new)
    sa, sb = set(A_.sheetnames), set(B_.sheetnames)
    if sa - sb:
        print("Sheets removed: " + ", ".join(sorted(sa - sb)))
    if sb - sa:
        print("Sheets added: " + ", ".join(sorted(sb - sa)))
    damage, fchg, ichg = [], [], []
    for sh in sorted(sa & sb):
        wa, wb_ = A_[sh], B_[sh]
        mr, mc = max(wa.max_row, wb_.max_row), max(wa.max_column, wb_.max_column)
        for r in range(1, mr + 1):
            for c in range(1, mc + 1):
                x, y = wa.cell(r, c).value, wb_.cell(r, c).value
                if x == y:
                    continue
                k = f"{sh}!{get_column_letter(c)}{r}"
                fx = isinstance(x, str) and x.startswith("=")
                fy = isinstance(y, str) and y.startswith("=")
                if fx and not fy:
                    damage.append((k, x, y))
                elif fx or fy:
                    fchg.append((k, x, y))
                else:
                    ichg.append((k, x, y))
    if damage:
        print(f"\nFORMULAS REPLACED BY TYPED VALUES ({len(damage)}): these cells no longer update")
        for k, x, y in damage[:40]:
            print(f"  {k}: {x}  ->  {y}")
    print(f"\nFormulas changed ({len(fchg)})")
    for k, x, y in fchg[:60]:
        print(f"  {k}: {x}  ->  {y}")
    print(f"\nTyped values changed ({len(ichg)})")
    for k, x, y in ichg[:60]:
        print(f"  {k}: {x}  ->  {y}")
    if a.values:
        script = recalc_script(a.recalc)
        va = numeric_values(load_workbook(recalculated_copy(a.old, script), data_only=True))
        vb = numeric_values(load_workbook(recalculated_copy(a.new, script), data_only=True))
        moved = [k for k in set(va) & set(vb) if va[k] != vb[k]]
        print(f"\nValues that moved after recalculation: {len(moved)}")
        for k in sorted(moved)[:40]:
            print(f"  {k}: {fmt(va[k])} -> {fmt(vb[k])}")


# ---------------------------------------------------------------- style
def cmd_style(a):
    wb = load_workbook(a.template)
    fonts, inputs, links, formulas, headers, titles, totals = Counter(), Counter(), Counter(), Counter(), Counter(), Counter(), Counter()
    nf = defaultdict(Counter)
    grid, tabs, widths, cf_kinds = Counter(), Counter(), Counter(), Counter()
    for ws in wb.worksheets:
        grid[bool(ws.sheet_view.showGridLines)] += 1
        if ws.sheet_properties.tabColor is not None and ws.sheet_properties.tabColor.rgb:
            tabs[str(ws.sheet_properties.tabColor.rgb)[-6:]] += 1
        widths[round(ws.column_dimensions["A"].width or 8.43)] += 1
        for rng in ws.conditional_formatting:
            for r in rng.rules:
                cf_kinds[r.type] += 1
        first = True
        for row in ws.iter_rows():
            for c in row:
                k = kind(c)
                if not k:
                    continue
                fonts[(c.font.name, float(c.font.sz or 11))] += 1
                if first and k == "text":
                    titles[(c.font.name, float(c.font.sz or 11), bool(c.font.b), font_rgb(c), fill_rgb(c))] += 1
                    first = False
                if k == "number":
                    inputs[font_rgb(c)] += 1
                elif k == "link":
                    links[font_rgb(c)] += 1
                elif k == "formula":
                    formulas[font_rgb(c)] += 1
                    if re.match(r"=\s*SUM\(", c.value, re.I) and c.font.b:
                        totals[(bool(c.font.b), c.border.top.style if c.border and c.border.top else None)] += 1
                if k == "text" and fill_rgb(c) and c.font.b:
                    headers[(font_rgb(c), fill_rgb(c), bool(c.font.b))] += 1
                if k in ("number", "formula", "link") and c.number_format != "General":
                    f_ = c.number_format
                    kindf = "percent" if "%" in f_ else "multiple" if 'x"' in f_ or "x" == f_[-1:] else "date" if re.search(r"[dmy]{2}", f_) else "number"
                    nf[kindf][f_] += 1
    top = lambda cnt, d=None: cnt.most_common(1)[0][0] if cnt else d
    style = {
        "source": os.path.basename(a.template),
        "font": {"name": top(fonts, ("Arial", 10.0))[0], "size": top(fonts, ("Arial", 10.0))[1]},
        "title": dict(zip(("name", "size", "bold", "color", "fill"), top(titles, ("Arial", 14.0, True, "000000", None)))),
        "header": dict(zip(("color", "fill", "bold"), top(headers, ("FFFFFF", "1F3864", True)))),
        "input_color": top(inputs, "0000FF"), "formula_color": top(formulas, "000000"), "link_color": top(links, "008000"),
        "total": {"bold": True, "top_border": (top(totals, (True, "thin")) or (True, "thin"))[1]},
        "number_formats": {k: v.most_common(1)[0][0] for k, v in nf.items()},
        "gridlines": top(grid, False), "tab_colors": [t for t, _ in tabs.most_common(6)],
        "label_column_width": top(widths, 40), "conditional_formatting_kinds": dict(cf_kinds),
    }
    for key, d in (("input_color", "0000FF"), ("formula_color", "000000"), ("link_color", "008000")):
        style[key] = _hex(style[key], d)
    style["title"]["color"] = _hex(style["title"].get("color"), "000000")
    style["title"]["fill"] = _hex(style["title"].get("fill"), None) if style["title"].get("fill") else None
    style["header"]["color"] = _hex(style["header"].get("color"), "FFFFFF")
    style["header"]["fill"] = _hex(style["header"].get("fill"), "1F3864")
    json.dump(style, open(a.o, "w"), indent=1)
    print(json.dumps(style, indent=1))
    print(f"style written: {a.o}. Check it by eye against the template before applying: inferred, not declared.")


def cmd_restyle(a):
    from openpyxl.styles import Font, PatternFill
    st = json.load(open(a.style))
    for key, d in (("input_color", "0000FF"), ("formula_color", "000000"), ("link_color", "008000")):
        st[key] = _hex(st.get(key), d)                                   # an older style file may hold "theme"
    st["title"] = dict(st.get("title") or {}, color=_hex((st.get("title") or {}).get("color"), "000000"),
                       fill=_hex((st.get("title") or {}).get("fill"), None))
    st["header"] = dict(st.get("header") or {}, color=_hex((st.get("header") or {}).get("color"), "FFFFFF"),
                        fill=_hex((st.get("header") or {}).get("fill"), "1F3864"))
    st.setdefault("font", {"name": "Arial", "size": 10.0})
    wb = load_workbook(a.model)
    B = Book(a.model, None, values=False)
    F = st["font"]
    n = Counter()
    for ws in wb.worksheets:
        ws.sheet_view.showGridLines = bool(st.get("gridlines", False))
        if st.get("label_column_width"):
            ws.column_dimensions["A"].width = max(ws.column_dimensions["A"].width or 0, st["label_column_width"])
        first = True
        for row in ws.iter_rows():
            for c in row:
                k = kind(c)
                if not k:
                    continue
                bold, italic = bool(c.font.b), bool(c.font.i)
                color = font_rgb(c) if font_rgb(c) != "theme" else "000000"
                size = F["size"]
                if first and k == "text":
                    t = st["title"]
                    c.font = Font(name=t.get("name") or F["name"], size=t.get("size") or 14, bold=t.get("bold", True), color=t.get("color") or "000000")
                    if t.get("fill"):
                        c.fill = PatternFill("solid", start_color=t["fill"], end_color=t["fill"])
                    first = False; n["title"] += 1
                    continue
                if k == "text" and fill_rgb(c) and bold:
                    h = st["header"]
                    c.font = Font(name=F["name"], size=size, bold=True, color=h["color"])
                    c.fill = PatternFill("solid", start_color=h["fill"], end_color=h["fill"])
                    n["header"] += 1
                    continue
                key = norm(ws.title, c.coordinate)
                if key in B.dep and B.typed(c):
                    color = st["input_color"]; n["input"] += 1
                elif k == "link":
                    color = st["link_color"]; n["link"] += 1
                elif k == "formula":
                    color = st["formula_color"]; n["formula"] += 1
                c.font = Font(name=F["name"], size=size, bold=bold, italic=italic, color=color)
                if k in ("number", "formula", "link") and c.number_format != "General":
                    kindf = "percent" if "%" in c.number_format else "multiple" if 'x"' in c.number_format else "number"
                    if kindf in st.get("number_formats", {}) and kindf != "number":
                        c.number_format = st["number_formats"][kindf]
    if st.get("tab_colors"):
        for i, ws in enumerate(wb.worksheets):
            ws.sheet_properties.tabColor = st["tab_colors"][i % len(st["tab_colors"])]
    wb.save(a.o)
    print(f"restyled {a.o}: " + ", ".join(f"{k} {v}" for k, v in n.items()) + ". Formulas and values untouched.")
    print(f"next: modelaudit.py {a.o} --input-color {st['input_color']} --link-color {st['link_color']}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--recalc", help="path to the xlsx skill's recalc.py")
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("map"); p.add_argument("model"); p.add_argument("-o"); p.add_argument("--top", type=int, default=25); p.set_defaults(f=cmd_map)
    p = sp.add_parser("trace"); p.add_argument("model"); p.add_argument("cell"); p.add_argument("--down", action="store_true")
    p.add_argument("--depth", type=int, help="levels to show; without it down to the typed inputs, or as far as one reply holds"); p.add_argument("--width", type=int, default=12); p.set_defaults(f=cmd_trace)
    p = sp.add_parser("whatif"); p.add_argument("model"); p.add_argument("--set", action="append", required=True)
    p.add_argument("--watch"); p.add_argument("--top", type=int, default=20); p.add_argument("-o"); p.set_defaults(f=cmd_whatif)
    p = sp.add_parser("diff"); p.add_argument("old"); p.add_argument("new"); p.add_argument("--values", action="store_true"); p.set_defaults(f=cmd_diff)
    p = sp.add_parser("style"); p.add_argument("template"); p.add_argument("-o", required=True); p.set_defaults(f=cmd_style)
    p = sp.add_parser("restyle"); p.add_argument("model"); p.add_argument("--style", required=True); p.add_argument("-o", required=True); p.set_defaults(f=cmd_restyle)
    a = ap.parse_args()
    for x in ("recalc",):
        if not hasattr(a, x):
            setattr(a, x, None)
    a.f(a)


if __name__ == "__main__":
    main()
