#!/usr/bin/env python3
"""modelmap: understand, edit safely and restyle any Excel model (yours, a client's, a company template).

Commands
  map      MODEL.xlsx [-o MAP.md]
           The whole workbook on one page. First in a few lines: what it is, where the answer is, what moves the
           answer most and what to look at first. Then problems, key outputs, inputs ranked by how far a tenth more
           moves the answer, switches, what each sheet does and how sheets feed each other, color conventions,
           conditional formatting and named ranges.
  trace    MODEL.xlsx "Sheet!C10" [--down] [--depth N]
           Precedents (what this cell is built from) or, with --down, dependents (what it feeds), as a tree
           with each cell's row label, period, value and formula. It goes down to the typed inputs, or says where it
           stopped, and names what it can't follow.
  whatif   MODEL.xlsx --set "Inputs!C8=0.12" [--set ...] [--watch "Summary!B6,Summary!B9"] [-o OUT.xlsx]
           Change inputs in a copy, recalculate it, and report what moved (the file itself is recalculated too unless the
           figures it holds prove right): the main results before and after,
           counts per sheet, the largest moves with labels, watched cells, the checks, and any new errors. A value is
           written as a person would: 0.12, 12%, 1,200, 2026-07-01, TRUE, Base.
  cases    MODEL.xlsx --cases '[{"input": "Inputs!B2", "low": 9, "high": 12, "reason": "..."}]' [--result "Summary!B1"] [--limit 0] -o OUT.xlsx
           A copy with one sheet more: the result in a low and a high case with the reasons, the inputs that move it
           most, and the value each input needs alone for the result to reach the limit.
  diff     OLD.xlsx NEW.xlsx [--values]
           What changed between two versions: sheets added or removed, formulas changed, formulas replaced by
           typed numbers (the commonest silent damage) or cleared, inputs changed, names and tables that point
           elsewhere, and with --values the results that moved.
  style    TEMPLATE.xlsx -o STYLE.json
           Read a company workbook's look: font, title and header styles, input and link colors, number
           formats by kind, gridlines, column widths, tab colors, conditional formatting kinds.
  restyle  MODEL.xlsx --style STYLE.json -o OUT.xlsx
           Apply that look by cell role (title, header, input, formula, link, total) without touching any
           formula or value. Then run modelaudit.py with --input-color and --link-color from STYLE.json.

Values come from a LibreOffice recalculation: the app's own (engines.sheets.qa), or a recalc.py named with
--recalc or the XLSX_RECALC environment variable.
"""
import argparse, atexit, datetime as dt, gc, json, math, os, pickle, re, shutil, subprocess, sys, tempfile, zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
import kitenv
kitenv.need("openpyxl")
kitenv.use_soffice()

from openpyxl import load_workbook
from openpyxl.utils.cell import coordinate_to_tuple
from openpyxl.worksheet._reader import FORMULA_TAG, WorkSheetParser
from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".."))
if APP not in sys.path:
    sys.path.append(APP)                    # the graph of a workbook is the app's own

from engines.sheets import effect
from engines.sheets import words as W
from engines.sheets.graph import Book as Graph
from engines.sheets.graph import is_check, letters, verdict
from engines.sheets.shake import Machine
from engines.sheets.trace import Tracer, figure, key_of, place
from meshpool_harness import xl_cells as XC


# ---------------------------------------------------------------- recalculation
def recalc_script(arg=None):
    """A recalc.py somebody named; without one the app recalculates itself."""
    return next((p for p in (arg, os.environ.get("XLSX_RECALC")) if p and os.path.exists(p)), None)


def _scratch(prefix):
    """A folder for copies of the user's workbook, gone when this script ends: before, each run left one behind."""
    d = tempfile.mkdtemp(prefix=prefix)
    atexit.register(shutil.rmtree, d, True)
    return d


def recalculated_copy(path, script=None):
    """(a recalculated copy of path, "") or (None, why there is none). The original is never touched."""
    tmp = _scratch("mm-")
    if script:
        p = os.path.join(tmp, os.path.basename(path))
        shutil.copy(path, p)
        out = subprocess.run([sys.executable, script, p, "180"], capture_output=True, text=True)
        try:
            said = json.loads(out.stdout[out.stdout.index("{"):])
        except ValueError:
            return None, "the recalculation stopped with an error"
        return (None, f"LibreOffice could not recalculate the workbook: {str(said['error'])[:200]}") if said.get("error") else (p, "")
    from engines.sheets import qa
    from meshpool_harness import office_runtime
    from meshpool_harness.lo_run import RunFailed
    try:
        return qa.recalc(path, tmp), ""
    except subprocess.TimeoutExpired:
        return None, "LibreOffice did not finish in time"
    except (RunFailed, RuntimeError, OSError) as e:
        return None, str(e) if office_runtime.is_unavailable(e) else f"LibreOffice could not recalculate the workbook: {str(e)[:200]}"


class _Cells(WorkSheetParser):
    """Reads the cells asked for and passes over the others: a workbook of a million cells has its typed ones in memory already."""

    def __init__(self, wanted, *a, **kw):
        super().__init__(*a, **kw)
        self.wanted = wanted

    def parse_row(self, row):
        return 0, [self.parse_cell(c) for c in row if c.get("r") in self.wanted]


class _Formulas(WorkSheetParser):
    """Reads what the formulas show and passes over the typed cells."""

    def parse_row(self, row):
        return 0, [self.parse_cell(c) for c in row if c.find(FORMULA_TAG) is not None]


def figures(path, bare=False):
    """[(sheet, {(row, column): what the formula there shows})] of a workbook as it is saved. Array formulas over several cells are not covered.
    bare: with the formulas that show nothing, as None."""
    seen, got = load_workbook(path, read_only=True, data_only=True), []
    try:
        for ws in seen.worksheets:
            held = {}
            with ws._get_source() as f:
                p = _Formulas(f, ws._shared_strings, data_only=True, epoch=seen.epoch, date_formats=seen._date_formats, timedelta_formats=seen._timedelta_formats)
                for _, cells in p.parse():
                    held.update(((c["row"], c["column"]), c["value"]) for c in cells if bare or c["value"] is not None)
            got.append((ws.title, held))
    finally:
        seen.close()
    return got


LARGE = 1_000_000                          # bytes of a file


def apart(do, path, *more):
    """What figures() or straight() gives. For a large workbook a process of its own works it out, beside the work of this one."""
    if os.path.getsize(path) > LARGE:
        out = os.path.join(_scratch("pa-"), "said")
        p = subprocess.run([sys.executable, os.path.abspath(__file__), "part", do.__name__, path, json.dumps(more), "-o", out], capture_output=True, text=True)
        if p.returncode == 0:
            with open(out, "rb") as f:
                return pickle.load(f)
    return do(path, *more)


def cmd_part(a):
    with open(a.o, "wb") as f:
        pickle.dump({"figures": figures, "straight": straight, "filled": filled}[a.what](a.model, *json.loads(a.more)), f)


class _Value:
    __slots__ = ("value",)

    def __init__(self, value):
        self.value = value


class _Sheet:
    def __init__(self, title):
        self.title, self._cells = title, {}


class Values:
    """What the formulas of `wb` show in its recalculated copy, in the shape the graph reads: values[sheet]._cells[row, column].value."""

    def __init__(self, path, wb):
        self.worksheets = [_Sheet(ws.title) for ws in wb.worksheets]
        self.sheetnames = [ws.title for ws in self.worksheets]
        self.by = dict(zip(self.sheetnames, self.worksheets))
        seen = load_workbook(path, read_only=True, data_only=True)
        try:
            for k, (ws, out) in enumerate(zip(wb.worksheets, self.worksheets)):
                want = {f"{letters(c)}{r}" for (r, c), x in getattr(ws, "_cells", {}).items() if x.data_type == "f"}
                for x in [x.value for x in getattr(ws, "_cells", {}).values() if isinstance(x.value, (ArrayFormula, DataTableFormula))]:
                    want.update(c for row in _block(x.ref) for c in row)
                # LibreOffice cuts long sheet names: by position then
                src = seen[ws.title] if ws.title in seen.sheetnames else seen.worksheets[k] if k < len(seen.worksheets) else None
                if not want or not hasattr(src, "_get_source"):
                    continue
                with src._get_source() as f:
                    p = _Cells(want, f, src._shared_strings, data_only=True, epoch=seen.epoch, date_formats=seen._date_formats, timedelta_formats=seen._timedelta_formats)
                    for _, cells in p.parse():
                        for c in cells:
                            if c["value"] is not None:
                                out._cells[c["row"], c["column"]] = _Value(c["value"])
        finally:
            seen.close()

    @classmethod
    def of(cls, read, wb):
        """The same from figures()."""
        out = cls.__new__(cls)
        out.worksheets, by = [_Sheet(ws.title) for ws in wb.worksheets], dict(read)
        out.sheetnames = [ws.title for ws in out.worksheets]
        out.by = dict(zip(out.sheetnames, out.worksheets))
        for k, sheet in enumerate(out.worksheets):                     # LibreOffice cuts long sheet names: by position then
            held = by.get(sheet.title) if sheet.title in by else read[k][1] if k < len(read) else {}
            sheet._cells = {at: _Value(v) for at, v in held.items()}
        return out

    def __getitem__(self, title):
        return self.by[title]


def _block(ref):
    from openpyxl.utils import range_boundaries
    a, b, c, d = range_boundaries(str(ref))
    return [[f"{letters(k)}{r}" for k in range(a, c + 1)] for r in range(b, min(d, b + 100_000) + 1)]


# ---------------------------------------------------------------- workbook model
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


def saved_values(path, wb):
    """The values the file was saved with, for a workbook that can't be recalculated here."""
    return Values(path, wb) if zipfile.is_zipfile(path) else None


class Book:
    """The workbook and its graph (engines.sheets.graph), the one reader of formulas in the app: what a table, a name, a whole column or an
    array formula reads is found there, for the map and the trace as for the audit."""

    def __init__(self, path, script=None, values=True, wb=None, stored=None, copy=None):
        """`wb`: the workbook, when it is open already; `stored`: its figures as the file has them, to be taken as they are; `copy`: a promise of
        its recalculated copy, when that is on its way."""
        self.path, self.fresh, self.why = path, False, ""
        vals = None
        if stored is not None:
            self.wb = wb
            vals = Values.of(stored, wb)
        elif values:
            with ThreadPoolExecutor(1) as beside:                        # LibreOffice works while the formulas are read
                copy = copy or beside.submit(recalculated_copy, path, script)
                self.wb = wb or opened(path)
                made, self.why = copy.result()
            self.fresh = made is not None
            vals = Values(made, self.wb) if made else saved_values(path, self.wb)
        else:
            self.wb = opened(path)
        self.graph = Graph(self.wb, vals, limit=10 ** 9)
        self.kept = self._from_the_file(vals) if self.fresh else []
        if self.kept:
            self.graph = Graph(self.wb, vals, limit=10 ** 9)
        self.graph.file = path

    def _from_the_file(self, vals):
        """The cells in a circle, or behind one, that end in an error here while the file holds their results: Excel settled them when its iteration was
        on, or a program did. Those results go into `vals` again."""
        lost = {x.key for x in self.graph.formulas if XC.is_error(x.v)}
        lost &= set(Machine(self.graph, work=False).loops) if lost else set()
        if not lost:
            return []
        had = saved_values(self.path, self.wb)
        got = {k: c.value for k in sorted(lost) if had is not None and (c := had[k[0]]._cells.get(k[1:])) is not None and not XC.is_error(c.value)}
        for (sheet, *at), v in got.items():
            vals[sheet]._cells[tuple(at)] = _Value(v)
        return list(got)

    def as_saved(self):
        """What is to be said of the results that were not worked out again, or ""."""
        if not self.kept:
            return ""
        off = "" if getattr(self.wb.calculation, "iterate", None) else ", and iteration is switched off in the file"
        return (f"{count(len(self.kept), 'result')} could not be worked out again here ({some((place(*k) for k in self.kept), 6)}): {'it rests' if len(self.kept) == 1 else 'they rest'} on a circular reference{off}. "
                f"The {'figure' if len(self.kept) == 1 else 'figures'} shown for {'it is the one' if len(self.kept) == 1 else 'them are those'} the file was saved with")

    def typed(self, c):
        """A cell that holds a figure somebody typed: the cells an array formula or a data table fills look the same in the file."""
        return kind(c) == "number" and (c.parent.title, c.row, c.column) not in self.graph.areas

    def feeds(self, c):
        return bool(self.graph.readers((c.parent.title, c.row, c.column)))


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


# ---------------------------------------------------------------- what stands in a workbook
def circles(b, m):
    """The circles among the formulas: sets of cells that each rest on all the others, or a cell that reads itself."""
    index, low, on, stack, out, inside = {}, {}, set(), [], [], set(m.loops)

    def reads(k):                                                  # without what a switch keeps the formula from reading now
        return [q for q in m.behind.get(k, ()) if q not in m.idle.get(k, ())]
    for start in m.loops:
        if start in index:
            continue
        todo = [(start, iter(reads(start)))]
        index[start] = low[start] = len(index)
        stack.append(start)
        on.add(start)
        while todo:
            v, rest = todo[-1]
            for q in rest:
                if q not in inside:
                    continue
                if q not in index:
                    index[q] = low[q] = len(index)
                    stack.append(q)
                    on.add(q)
                    todo.append((q, iter(reads(q))))
                    break
                if q in on:
                    low[v] = min(low[v], index[q])
            else:
                todo.pop()
                if todo:
                    low[todo[-1][0]] = min(low[todo[-1][0]], low[v])
                if low[v] == index[v]:
                    comp = []
                    while not comp or comp[-1] != v:
                        comp.append(stack.pop())
                        on.discard(comp[-1])
                    if len(comp) > 1 or v in reads(v):
                        out.append(sorted(comp))
    return out


HERE_ONLY, ELSEWHERE = "function", "file"


def blamed(b, m):
    """{cell that shows an error: why}: "function" when it uses, or rests on, a function LibreOffice doesn't know, "file" when that is another
    workbook, "" for an error of the workbook itself."""
    out = {}
    for x in b.cells.values():
        if x.f is None and XC.is_error(x.v):
            out[x.key] = ""
    for k in m.at or [x.key for x in b.formulas]:
        x = b.cells[k]
        if not XC.is_error(x.v):
            continue
        held = [out[q] for q in m.behind.get(k, ()) if q in out] + [out[y.key] for y in b.reads(x) if y.f is None and y.key in out]
        if "" in held:
            out[k] = ""
        elif re.search(r"\[[^\]]+\.xl\w+\]|\[\d+\][^\[\]!]*!", x.f or "", re.I):
            out[k] = ELSEWHERE
        elif held:
            out[k] = held[0]
        else:
            out[k] = HERE_ONLY if str(x.v) == "#NAME?" and XC.unknown_functions(x.f) and not XC.own_functions(x.f) else ""
    return out


def not_known(b, blame):
    """One sentence for the cells that have no value here through no fault of the workbook, or ""."""
    said = []
    for why in (HERE_ONLY, ELSEWHERE):
        cells = [k for k, w in blame.items() if w == why]
        if not cells:
            continue
        fs = sorted({f for k in cells for f in XC.unknown_functions(b.cells[k].f)})
        at = some([place(*k) for k in cells], 6)
        said.append(f"{at}: {'uses ' if len(cells) == 1 else 'they use '}{', '.join(fs[:4]) or 'a function'}, or a cell that does, which LibreOffice does not know. Excel works it out" if why == HERE_ONLY
                    else f"{at}: {'it reads' if len(cells) == 1 else 'they read'} another workbook, which was not opened")
    return ". ".join(said)


def some(items, n):
    items = list(items)
    return ", ".join(items[:n]) + (f" and {len(items) - n:,} more" if len(items) > n else "")


def count(n, word):
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def points_of(d):
    d = round(100 * d, 1 if abs(d) >= 0.001 else 3)
    return f"{d:+g} point{'' if abs(d) == 1 else 's'}"


def moved_by(d):
    """How far a result moves, in words."""
    return "from nothing" if math.isinf(d) else f"{d:+.1%}" if abs(d) < 10 else f"{1 + d:,.0f} times" if d > 0 else f"{d:+,.0%}"


# ---------------------------------------------------------------- map
def _timeline(b, sheet):
    """"row 1: 2026 to 2030 (5 columns)": the longest line of periods on a sheet, or ""."""
    best = None
    for down, side in ((False, b.head_rows), (True, b.head_cols)):
        for at, heads in side.get(sheet, {}).items():
            hs = [h for _, h in sorted(heads.items()) if h.period and h.cell is not None]
            hs = list({h.cell.key: h for h in hs}.values())
            if len(hs) >= 2 and (best is None or len(hs) > len(best[2])):
                best = (down, at, hs)
    if best is None:
        return "", ("", "")
    down, at, hs = best
    at = at[1] if down else at                                         # a heading column is held as (its first row, its column)
    ends = (hs[0].text, hs[-1].text)
    return f"{'column ' + letters(at) if down else f'row {at}'}: {ends[0]} to {ends[1]} ({len(hs)} {'rows' if down else 'columns'})", ends


def _title(b):
    """The heading of the first sheet, when it has one: text that stands alone in its row above everything else."""
    for ws in b.wb.worksheets[:1]:
        rows = b.by_sheet.get(ws.title, {})
        first = next(iter(rows.items()), None)
        if first and len({x.key for x in first[1].values()}) == 1 and len(rows) > 1:
            x = next(iter(first[1].values()))
            if isinstance(x.v, str) and 3 <= len(x.v.strip()) <= 120 and not XC.is_error(x.v):
                return " ".join(x.v.split())
    return ""


def _list_of(b):
    """What a sheet without formulas is a list of: (sheet, its headings, rows)."""
    sheet = max(b.sheets, key=lambda s: len(b.by_sheet.get(s, ())), default=None)
    rows = b.by_sheet.get(sheet, {})
    for r, row in rows.items():
        heads = [" ".join(str(x.v).split())[:40] for x in row.values() if isinstance(x.v, str)]
        if len(heads) >= 2:
            return sheet, heads, sum(1 for q in rows if q > r)
    return sheet, [], len(rows)


def _alike(rows):
    """Sheets one after another that do the same (Unit 1 to Unit 20) as one entry: [(first number, [names], entry)]."""
    out = []
    for n, name, entry in rows:
        if out and out[-1][2] == entry:
            out[-1][1].append(name)
        else:
            out.append((n, [name], entry))
    return [part for n, names, e in out for part in ([(n, names, e)] if len(names) > 3 else [(n + i, [x], e) for i, x in enumerate(names)])]


EMPTY = "The file was saved without the results of its formulas and could not be recalculated here."


def cmd_map(a):
    B = Book(a.model, recalc_script(a.recalc))
    b = B.graph
    m = Machine(b, work=B.fresh)
    if not B.fresh and not m.why:
        m.why = B.why
    D = effect.drivers(b, m)
    label = lambda x: "" if (said := effect._label(b, x)) == x.where else said.replace("|", "/")
    checks = {s for s in b.sheets if W._has(s, W.CHECK)}
    front, hidden = effect._front(b, checks), [ws.title for ws in B.wb.worksheets if ws.sheet_state != "visible"]
    ins, counts = defaultdict(list), defaultdict(Counter)
    for k in m.direct:
        x = b.cells.get(k)
        if x is not None and x.typed:
            ins[k[0]].append(k)
    for x in b.cells.values():
        counts[x.sheet]["formula" if x.f else "text" if isinstance(x.v, str) else "number"] += 1
    flows, files = Counter(), set()
    for x in b.formulas:
        for n in x.refs:
            if "[" in n[1]:
                files.add(b.names.file(n[1]))
            elif n[1] != x.sheet and n[1] in b.by_sheet:
                flows[n[1], x.sheet] += 1
    rows = []
    for n, ws in enumerate(B.wb.worksheets, 1):
        s, c = ws.title, counts[ws.title]
        i, f = len(ins[s]), c["formula"]
        role = ("checks" if s in checks and f else "results" if s in front and f else "inputs" if i >= 3 and i > f else "calculations" if f else "inputs" if i else
                "data" if c["number"] >= 10 else "notes" if c else "empty")
        rows.append((n, s, (role, ws.dimensions, i, f, _timeline(b, s)[0], ws.sheet_state != "visible")))
    groups = _alike(rows)
    called = {s: f"{names[0]} to {names[-1]}" if len(names) > 1 else s for _, names, _ in groups for s in names}
    flow = Counter()
    for (t, s), n in flows.items():
        flow[called[t], called[s]] += n
    bad = blamed(b, m) if b.formulas else {}
    errs = [k for k, w in bad.items() if not w]
    loops = circles(b, m)
    unknown = not_known(b, bad)
    late = m.why and not m.at and b.formulas
    L = []
    w = L.append

    # ---- the few lines to start from
    w(f"# Workbook map: {os.path.basename(a.model)}\n")
    w("## In short\n")
    title = _title(b)
    line = ([t for t in (_timeline(b, s)[1] for s in sorted(b.sheets, key=lambda s: -counts[s]["formula"])) if t[0]] or [("", "")])[0]
    what = (f"\"{title}\", " if title else "") + f"{count(len(B.wb.worksheets), 'sheet')} with {count(len(b.formulas), 'formula')} and {count(sum(map(len, ins.values())), 'typed figure')} that feed them"
    if b.formulas:
        w(f"- What it is: {what}{f', {line[0]} to {line[1]}' if line[0] else ''}. " + ". ".join(f"{role.capitalize()}: {some((called_ for called_ in dict.fromkeys(called[s] for _, s, e in rows if e[0] == role)), 5)}"
                                                                                           for role in ("inputs", "calculations", "results", "checks", "data") if any(e[0] == role for _, _, e in rows)) + ".")
    else:
        sheet, heads, many = _list_of(b)
        w(f"- What it is: {f'{chr(34)}{title}{chr(34)}, ' if title else ''}a workbook without formulas ({count(len(B.wb.worksheets), 'sheet')}). Nothing in it is worked out, so it is a list or a page and no model."
          + (f" Its largest sheet, {sheet}, has {count(many, 'row')}" + (f" under {some(heads, 8)}" if heads else "") + "." if sheet and many else ""))
    show = lambda x: figure(x.v, x.fmt) + (" (as saved)" if x.key in as_saved else "")
    as_saved = set(B.kept)
    none = not B.fresh and all(x.v is None for x in b.formulas)       # written by a program and never opened in Excel
    if D.outputs:
        first = D.answer or D.outputs[0]
        rest = [x for x in D.outputs if x is not first][:3]
        w(f"- The answer: {place(*first.key)}{', ' + label(first) if label(first) else ''} = {show(first)}." + (" Also " + "; ".join(f"{place(*x.key)}{', ' + label(x) if label(x) else ''} = {show(x)}" for x in rest) + "." if rest else ""))
    elif b.formulas:
        w("- The answer: not known. " + EMPTY if none else "- The answer: no cell stands out as the result of this workbook.")
    best = [d for d in D.inputs if d.result is D.answer]
    if best:
        w(f"- What moves {place(*D.answer.key)} most: " + "; ".join(f"{_cells(d.cells)}{', ' + d.label.replace('|', '/') if d.label != d.cells[0].where else ''} ({figure(d.now, d.cells[0].fmt)}): {_step(d)} moves it {points_of(d.then - d.result.v) if '%' in str(d.result.fmt or '') and number(d.then) and number(d.result.v) else moved_by(d.share)}" for d in best[:3]) + ".")
    for x, said, options in D.choices[:2]:
        w(f"- A choice: {place(*x.key)}, {said.replace('|', '/')}, is {figure(x.v, x.fmt)}: " + "; ".join(f"with {figure(d.tried)}, {place(*d.result.key)} is {_then(d)}" if d.result is not None else f"with {figure(d.tried)} no main result moves" for d in options[:3]) + ".")
    first = []
    if loops:
        first.append(f"{count(len(loops), 'circular reference')} ({some((place(*k) for k in loops[0]), 3)})")
    if errs:
        first.append(f"{count(len(errs), 'cell')} with an error value ({some((place(*k) for k in errs), 3)})")
    if hidden:
        first.append(f"{count(len(hidden), 'hidden sheet')} ({some(hidden, 3)})")
    if files:
        first.append(f"figures read from other workbooks ({some(sorted(files), 3)})")
    if first:
        w("- Look first at: " + "; ".join(first) + ".")
    if B.kept:
        w(f"- {B.as_saved()}.")
    if b.formulas and not B.fresh:
        w(f"- {'Not recalculated' if none else 'The values are those the file was saved with'}: {B.why.rstrip('.')}.")
    w("\nSheet roles are read from what the sheets do. This is a map and not a check: excel_audit looks for what is wrong.")

    w("\n## Problems\n")
    w(f"- Circular references: {'not looked for: ' + m.why if late else len(loops)}" + "".join(f"\n  - {some((place(*k) for k in c), 6)}" for c in loops[:5]) + (f"\n  - and {len(loops) - 5} more" if len(loops) > 5 else ""))
    w(f"- Links to other workbooks: {some(sorted(files), 10) or 'none'}")
    if B.fresh or not b.formulas:
        w(f"- Formula errors after recalculation: {len(errs)}" + (" (" + some((f"{place(*k)} {b.cells[k].v}" for k in errs), 12) + ")" if errs else ""))
    else:
        w(f"- Formula errors: not known. Not recalculated, and the file holds no results: {B.why}" if none else f"- Formula errors in the saved values: {len(errs)}" + (" (" + some((f"{place(*k)} {b.cells[k].v}" for k in errs), 12) + ")" if errs else "") + f". Not recalculated: {B.why}")
    if B.kept:
        w(f"- Not worked out again: {some((place(*k) for k in B.kept), 12)}")
    if unknown:
        w(f"- No value here: {unknown}.")
    w(f"- Hidden sheets: {some(hidden, 20) or 'none'}")

    w("\n## Key outputs\n")
    if D.outputs:
        w("What the rest of the workbook works towards, the most important first.\n")
        w("| Cell | Label | Value | Formula |")
        w("| --- | --- | --- | --- |")
        for x in D.outputs:
            w(f"| {place(*x.key)} | {label(x)[:70]} | {show(x)} | `{str(x.f)[:70].replace('|', '/')}` |")
    else:
        w("None: the workbook has no formulas." if not b.formulas else "Not known. " + EMPTY if none else "None that stands out.")

    w("\n## Inputs that drive the most\n")
    if D.why and b.formulas:
        ranked = _by_reach(b, m)
        w(f"Ranked by how many formulas rest on them, because {D.why}.\n")
        w("| Cell | Label | Value | Formulas that rest on it |")
        w("| --- | --- | --- | --- |")
        for n, x in ranked[:min(a.top, 15)]:
            w(f"| {place(*x.key)} | {label(x)[:70]} | {show(x)} | {n:,} |")
    elif D.inputs:
        w("Each was moved alone and the model worked out again, the choices left as they are. Figures of one line over time, and the rows of a list, moved together.\n")
        w("| Cell | Label | Value | Moved to | Result | Becomes | Moves by |")
        w("| --- | --- | --- | --- | --- | --- | --- |")
        for d in D.inputs[:min(a.top, 15)]:
            w(f"| {_cells(d.cells)} | {'' if d.label == d.cells[0].where else d.label[:70].replace('|', '/')} | {figure(d.now, d.cells[0].fmt)}{' and on' if len(d.cells) > 1 else ''} | {figure(d.tried, d.cells[0].fmt)} | {place(*d.result.key)} | {figure(d.then, d.result.fmt)} | {moved_by(d.share)} |")
        if len(D.inputs) > min(a.top, 15):
            w(f"\nand {len(D.inputs) - min(a.top, 15):,} more that move them less.")
    else:
        w("None: no typed figure moves a main result." if b.formulas else "None: the workbook has no formulas.")
    if D.still:
        w(f"\nMove none of the main results as things stand: {some((f'{_cells(d.cells)}' + (f' ({d.label[:40]})' if d.label != d.cells[0].where else '') for d in D.still), 8)}.")
    for kind, why in effect.WHY.items():
        if ds := [d for k, d in D.aside if k == kind]:
            w(f"\nNot ranked, because {why}: {some((f'{_cells(d.cells)}' + (f' ({d.label[:40]})' if d.label != d.cells[0].where else '') for d in ds), 8)}.")
    if D.unknown:
        w(f"\nTheir effect is not known: {some((place(*x.key) for _, x, _ in D.unknown), 8)}, because {D.unknown[0][2]}.")
    if D.left:
        w(f"\n{count(D.left, 'input')} were not tried: the time ran out. Those that most formulas read came first.")

    w("\n## Conventions found\n")
    colors = _colors(B, ins)
    for role in ("input", "formula", "link"):
        if colors[role]:
            w(f"- {role} font colors: " + ", ".join(f"{col} ({n_:,})" for col, n_ in colors[role].most_common(4)))
    w("\nWhen editing, follow these conventions, not your own: the workbook's style wins.\n")

    w("## Scenario switches and lists (data validation)\n")
    for x, said, options in D.choices:
        w(f"- {place(*x.key)}, {said.replace('|', '/')} = {figure(x.v, x.fmt)}: formulas choose by it; other options {some((figure(d.tried) for d in options), 5)}")
    lists = [f"- {ws.title}!{dv.sqref}: {dv.type} {dv.formula1 or ''}".rstrip()[:200] for ws in B.wb.worksheets for dv in getattr(getattr(ws, "data_validations", None), "dataValidation", ())]
    capped(w, lists, 15, "" if D.choices else "- none")

    w("\n## Sheets\n")
    w("| # | Sheet | Role | Used range | Inputs (typed figures feeding formulas) | Formulas | Links in from | Timeline |")
    w("| --- | --- | --- | --- | --- | --- | --- | --- |")
    lines = []
    for n, names, (role, dims, i, f, when, hid) in groups:
        name = called[names[0]]
        src = some((f"{t} ({n_:,})" for (t, s), n_ in flow.most_common() if s == name and t != name), 5)
        lines.append(f"| {n if len(names) == 1 else f'{n}-{n + len(names) - 1}'} | {name}{f' ({len(names)} sheets alike)' if len(names) > 1 else ''} | {role}{', hidden' if hid else ''} | {dims} | {i:,} | {f:,} | {src or '-'} | {when or '-'} |")
    capped(w, lines, 40)
    w("\n## How the sheets feed each other\n")
    w("Each line is `source -> user (number of references)`.\n")
    w("```")
    capped(w, [f"{t} -> {s} ({n_:,})" for (t, s), n_ in flow.most_common()], 30, "none")
    w("```")
    back = [(t, s) for (t, s) in flow if (s, t) in flow and t < s]
    if back:
        w("\nTwo-way links (each sheet reads the other): " + some((f"{t} <-> {s}" for t, s in back), 10))

    w("\n## Conditional formatting\n")
    rules = []
    for ws in B.wb.worksheets:
        for rng in getattr(ws, "conditional_formatting", ()):
            for r in rng.rules:
                extra = f" {r.operator} {r.formula}" if getattr(r, "operator", None) else (f" {r.formula}" if r.formula else "")
                broken = " BROKEN (#REF!)" if r.formula and any("#REF!" in str(x) for x in r.formula) else ""
                rules.append((not broken, f"- {ws.title}!{rng.sqref}: {r.type}{extra}"[:200] + broken))
    capped(w, [t for _, t in sorted(rules, key=lambda t: t[0])], 15, "- none")
    w("\n## Named ranges\n")
    capped(w, [f"- {n} = {d}" for n, d in b.names.items()] + [f"- {n} on {s} = {d}" for (s, n), d in b.names.local.items()], 25, "- none")
    text = "\n".join(L) + "\n"
    if a.o:
        with open(a.o, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"map written: {a.o}")
    else:
        print(text)


def capped(w, lines, n, none=""):
    for t in lines[:n]:
        w(t)
    if len(lines) > n:
        w(f"- and {len(lines) - n:,} more")
    elif not lines and none:
        w(none)


def _cells(xs):
    """"Model!B4" or "Model!B4 to D4", for the figures that moved together."""
    return place(*xs[0].key) + (f" to {xs[-1].at}" if len(xs) > 1 else "")


def _step(d):
    a, z = d.now, d.tried
    if isinstance(a, (dt.date, dt.datetime)):
        return "30 days later"
    if a and isinstance(a, (int, float)) and math.isclose(z / a, 1.1, rel_tol=1e-6):
        return "a tenth more"
    if a and isinstance(a, (int, float)) and math.isclose(z / a, 0.9, rel_tol=1e-6):
        return "a tenth less"
    return f"{figure(z, d.cells[0].fmt)} instead" + (", the others alike," if len(d.cells) > 1 else "")


def _then(d):
    return f"{figure(d.then, d.result.fmt)} instead of {figure(d.result.v, d.result.fmt)}"


def _by_reach(b, m, tries=300):
    """[(the formulas that rest on it, input)], the most first; the inputs that most formulas read directly are the ones counted."""
    held = sorted(((len(us), k) for k, us in m.direct.items() if k in b.cells and b.cells[k].typed), key=lambda t: (-t[0], t[1]))[:tries]
    out = []
    for _, k in held:
        seen, todo = set(m.direct[k]), list(m.direct[k])
        while todo:
            for u in m.users.get(todo.pop(), ()):
                if u not in seen:
                    seen.add(u)
                    todo.append(u)
        out.append((len(seen), b.cells[k]))
    return sorted(out, key=lambda t: (-t[0], t[1].where))


def _colors(B, ins):
    out, known = defaultdict(Counter), {}

    def color(ws, r, c):
        x = ws._cells.get((r, c))
        if x is None:
            return None
        i = x._style.fontId
        if i not in known:
            known[i] = font_rgb(x)
        return known[i]
    for s, ks in ins.items():
        ws = B.wb[s]
        out["input"].update(color(ws, r, c) for _, r, c in ks)
    for x in B.graph.formulas:
        out["link" if x.link is not None and x.link[1] != x.sheet else "formula"][color(B.wb[x.sheet], x.r, x.c)] += 1
    for t in out.values():
        t.pop(None, None)
    return out


# ---------------------------------------------------------------- trace
def cmd_trace(a):
    from engines.sheets.trace import trace
    B = Book(a.model, recalc_script(a.recalc))
    text, ok = trace(B.graph, a.cell, a.down, a.depth, a.width)
    if not ok:
        sys.exit(text)
    if not B.fresh:
        text += "\n\nThe workbook could not be recalculated here: the values are those it was saved with."
    elif B.kept:
        text += f"\n\n{B.as_saved()}."
    print(text)


# ---------------------------------------------------------------- comparing two workbooks
CHANCE = re.compile(r"(?i)\b(RAND|RANDBETWEEN|RANDARRAY|NOW)\s*\(")
CHANCE_IN = re.compile(CHANCE.pattern.encode())


def alike(x, y):
    """The same value: 10 and 10.0 are, 10 and the text "10", or TRUE and 1, are not; the last digits of a calculation don't count."""
    if number(x) and number(y):
        return math.isclose(x, y, rel_tol=1e-9, abs_tol=1e-9)
    if number(x) or number(y) or isinstance(x, bool) or isinstance(y, bool):
        return x is y
    return x == y


def number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def said(v, fmt=""):
    return "nothing" if v is None or v == "" else figure(v, fmt)


def change(x, y, fmt=""):
    """" +4.2%", or the difference where a share says nothing. A result that is itself a percentage moves by points: 15.3% to 13.1% is -2.2 points."""
    if number(x) and number(y) and "%" in str(fmt or ""):
        return points_of(y - x)
    if not number(x) or not number(y) or not x:
        return ""
    return moved_by((y - x) / abs(x))


def size(x, y):
    """How much a value moved, to sort by: a new error or another text first."""
    if not number(x) or not number(y):
        return math.inf
    return abs(y - x) / max(abs(x), 1e-9)


def resting(m, keys):
    """The formulas that rest on these cells."""
    seen, todo = set(), list(keys)
    while todo:
        k = todo.pop()
        for u in [*m.direct.get(k, ()), *m.users.get(k, ())]:
            if u not in seen:
                seen.add(u)
                todo.append(u)
    return seen


def by_chance(b, m):
    """The cells that show something else at every calculation (RAND, NOW), or rest on one that does."""
    own = {x.key for x in b.formulas if CHANCE.search(re.sub(r'"[^"]*"', '""', x.f))}
    return own | resting(m, own)


def table_of(rows):
    """Lines "cell  label  old -> new  change", in columns."""
    a = min(max((len(r[0]) for r in rows), default=0), 34)
    n = min(max((len(r[1]) for r in rows), default=0), 48)
    return [f"  {r[0]:{a}}  {r[1][:48]:{n}}  {r[2]} -> {r[3]}{'  ' + r[4] if r[4] else ''}" for r in rows]


def show(lines):
    for t in lines:
        print(t)


def failing(b):
    """The checks of a workbook that don't hold, and how many there are."""
    checks = {s for s in b.sheets if W._has(s, W.CHECK)}
    seen = [x for x in b.formulas if is_check(x) and (x.sheet in checks or W._has(b.name(x), W.CHECK)) and verdict(x.v) is not None]
    return {x.key for x in seen if verdict(x.v) is False}, len(seen)


# ---------------------------------------------------------------- what-if
def checks_flag(b):
    """The overall answer of a checks sheet, 1 or 0, when it has one."""
    for s in b.sheets:
        if "check" in s.lower():
            for row in b.by_sheet[s].values():
                for x in row.values():
                    if isinstance(x.v, str) and re.search(r"all checks|overall", x.v, re.I):
                        for c, y in sorted(row.items()):
                            if c > x.c and isinstance(y.v, (int, float)):
                                return y.v
    return None


_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٪−", "01234567890123456789.%-")
_ISO = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?")
_DAY = re.compile(r"(\d{1,2})[/.](\d{1,2})[/.](\d{4})")


def typed_value(text, now):
    """What a person means by `text` in a cell that holds `now`: a number, a share, a date, yes or no, a formula or a text."""
    t = text.strip()
    if not t:
        return None
    if t.startswith("="):
        return t
    if isinstance(now, str) and not now.startswith("=") and not re.fullmatch(r"-?\d+(\.\d+)?(e[-+]?\d+)?", t, re.I):
        return text                                                     # a text stays one: "8%" in a cell of names is a name
    if t.upper() in ("TRUE", "FALSE"):
        return t.upper() == "TRUE"
    if (d := _ISO.fullmatch(t)):
        try:
            return dt.datetime(*(int(g or 0) for g in d.groups()))
        except ValueError:
            sys.exit(f"{t} is not a date. Write a date as 2026-07-01.")
    if (d := _DAY.fullmatch(t)):
        a, z, y = map(int, d.groups())
        if a <= 12 and z <= 12 and a != z:
            sys.exit(f"{t} can be read as two dates. Write it as {y}-{z:02d}-{a:02d} or {y}-{a:02d}-{z:02d}.")
        try:
            return dt.datetime(y, min(a, z) if max(a, z) > 12 else z, max(a, z) if max(a, z) > 12 else a)
        except ValueError:
            sys.exit(f"{t} is not a date. Write a date as 2026-07-01.")
    n = re.sub(r"[\s\u00a0\u202f٬]|^[$€£]|[$€£]$", "", t.translate(_DIGITS))
    share = n.endswith("%")
    n = n.rstrip("%")
    if re.fullmatch(r"\(.+\)", n):
        n = "-" + n[1:-1]
    if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", n):
        n = n.replace(",", "")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+,\d+", n):
        n = n.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d*,\d+", n):
        n = n.replace(",", ".")
    try:
        if not re.fullmatch(r"[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?", n, re.I):
            raise ValueError
        v = float(n)
    except ValueError:
        return text
    v = float(f"{v / 100:.15g}") if share else v
    return int(v) if re.fullmatch(r"[-+]?\d+", n) and not share else v


def is_share(b, x):
    """A typed figure below 1 whose name or use says that it is a share: "Growth" 0.1, whatever format the cell has."""
    return x is not None and (b.is_ratio(x) or b.kind(x) in ("growth", "margin", "tax_rate", "rate", "share", "discount_rate", "inflation"))


MANY_CELLS = re.compile(rb'<f\b[^>]*\bt="(?:array|dataTable)"')
SHOWN = re.compile(rb"(</f>|<f\b[^>]*/>)\s*(?:<v>([^<]*)</v>|<v\s*/>)")
FULL = b' fullCalcOnLoad="1"'


def straight(path, sets, out):
    """The changed copy by patch(): ({cell: its value}, what patch() says), or None when it takes more than new values: a formula written in or
    typed over, a date, an empty cell."""
    new = {}
    try:
        wb = load_workbook(path, read_only=True)
        try:
            for s in sets:
                m = _SET.fullmatch(s)
                got = key_of(m[1].strip(), wb.sheetnames) if m else None
                if got is None:
                    return None
                r, c = coordinate_to_tuple(got[1])
                now = next(wb[got[0]].iter_rows(min_row=r, max_row=r, min_col=c, max_col=c, values_only=True), (None,))[0]
                v = typed_value(m[2], now) if now is not None and not (isinstance(now, str) and now.startswith("=")) else None
                if not isinstance(v, (bool, int, float, str)) or isinstance(v, str) and v.startswith("=") or isinstance(now, (dt.date, dt.time, dt.timedelta)):
                    return None
                new[got[0], r, c] = v
        finally:
            wb.close()
    except (KeyError, ValueError, OSError, zipfile.BadZipFile, SystemExit):      # SystemExit: a value that can't be read; the usual way says so
        return None
    sure = patch(path, new, out)
    return None if sure is None else (new, sure)


def patch(path, new, out, keep=False):
    """Writes a copy with these values ({cell: a number, a text, yes or no}) into the parts of the file, without opening the workbook: every formula
    loses the figure it shows (keep=True: it keeps it), and all else stays byte for byte. Whether the figures of the file can be believed when they prove right; None when
    the file can't be written this way (an array formula, another kind of file), and then there is no copy."""
    from xml.sax.saxutils import escape
    from meshpool_harness.xl_values import _sheet_parts
    sure = True
    try:
        with zipfile.ZipFile(path) as z, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as to:
            part = {name: sheet for sheet, name in _sheet_parts(z).items()}
            if {k[0] for k in new} - set(part.values()) or any(n.startswith("xl/worksheets/") and n.endswith(".xml") and n not in part for n in z.namelist()):
                return None                                            # written by a program that names its parts another way
            for info in z.infolist():
                data = z.read(info)
                if info.filename in part:
                    if MANY_CELLS.search(data) or b"<sheetData" not in data:
                        return None
                    if not keep:
                        all_ = data.count(b"</f>") + len(re.findall(rb"<f\b[^>]*/>", data))
                        sure = sure and not CHANCE_IN.search(data) and sum(bool(m[2]) for m in SHOWN.finditer(data)) == all_
                        data = SHOWN.sub(rb"\1", data)
                    for (sheet, r, c), v in new.items():
                        if sheet == part[info.filename]:
                            said = (b' t="b"', b"<v>%d</v>" % v) if isinstance(v, bool) else (b"", b"<v>%s</v>" % repr(v).encode()) if number(v) else \
                                   (b' t="inlineStr"', b'<is><t xml:space="preserve">' + escape(v).encode("utf-8") + b"</t></is>")
                            data, n = re.subn(rb'<c\b([^>]*?\sr="%s"[^>]*?)(?:/>|>((?:(?!</c>).)*)</c>)' % f"{letters(c)}{r}".encode(),
                                              lambda m: b"<c" + re.sub(rb'\st="[^"]*"', b"", m[1]) + said[0] + b">" + said[1] + b"</c>", data, count=1, flags=re.S)
                            if not n:
                                return None
                elif info.filename == "xl/workbook.xml":               # Excel works it out when it opens the copy
                    data = re.sub(rb'\sfullCalcOnLoad="[^"]*"', b"", data)
                    data = re.sub(rb"<calcPr\b", b"<calcPr" + FULL, data) if b"<calcPr" in data else data
                to.writestr(info, data, zipfile.ZIP_DEFLATED)
    except (KeyError, ValueError, OSError, zipfile.BadZipFile):
        return None
    return sure


def filled(path, new):
    """figures() of the file with these values ([sheet, row, column, value]) written in and recalculated, for engines.sheets.fill_in, which opens
    the file meanwhile. None when patch() can't write them or there is no recalculation."""
    copy = os.path.join(_scratch("fi-"), "filled_" + os.path.basename(path))
    made = recalculated_copy(copy)[0] if patch(path, {(sh, r, c): v for sh, r, c, v in new}, copy, keep=True) is not None else None
    return figures(made, bare=True) if made else None


def proved(b, m, touched, now):
    """Whether the figures that the file holds are the right ones, so that nobody has to work them out again. What rests on the change comes out the
    same in our own evaluator, and all else comes out of the changed copy as the file has it."""
    return not m.why and all(x.key not in m.lost if x.key in touched else alike(x.v, now.get(x.key)) for x in b.formulas)


_SET = re.compile(r"(?s)(.*?\$?[A-Za-z]{1,3}\$?\d+)\s*=(.*)")


def cmd_whatif(a):
    from openpyxl.cell.cell import MergedCell
    script, macros = recalc_script(a.recalc), a.model.lower().endswith(".xlsm")
    new = os.path.join(_scratch("wi-"), "changed_" + os.path.basename(a.model))
    with ThreadPoolExecutor(4) as beside:
        plan = beside.submit(apart, straight, a.model, a.set, new)

        def worked():
            made, why = recalculated_copy(new, script) if plan.result() else (None, "")
            return made, why, apart(figures, made) if made else None
        done = beside.submit(worked)
        held = beside.submit(lambda: apart(figures, a.model) if (plan.result() or (0, 0))[1] else None)
        copy = beside.submit(lambda: None if (plan.result() or (0, 0))[1] else recalculated_copy(a.model, script))
        first = opened(a.model)
        quick, held = plan.result(), held.result()
        B = Book(a.model, wb=first, stored=held) if held else Book(a.model, wb=first, copy=copy)
        made, why, read = done.result()
        b, m = B.graph, Machine(B.graph, work=bool(held), seconds=60)
        if read:
            read = {(x.title, *at): v.value for x in Values.of(read, first).worksheets for at, v in x._cells.items()}
        if held and read and proved(b, m, resting(m, quick[0]), read):
            B.fresh = True
        elif held:
            B = Book(a.model, script, wb=first)
            b, m = B.graph, Machine(B.graph, work=False)
    if not B.fresh:
        sys.exit(f"Nothing was changed: the workbook can't be recalculated here, so what the change does can't be known. {B.why}.")
    wb = opened(a.model, keep_vba=True) if macros and not quick else B.wb
    name = Tracer(b).name
    called = lambda k: name(b.cells[k]) if k in b.cells else ""
    keys, given = [], {}
    for s in a.set:
        m_ = _SET.fullmatch(s)
        if not m_:
            sys.exit(f"{s}: write a change as Sheet!B2=0.12")
        got = key_of(m_[1].strip(), wb.sheetnames)
        if got is None:
            cell_key(m_[1].strip(), wb)
        r, c = coordinate_to_tuple(got[1])
        key, cell = (got[0], r, c), wb[got[0]].cell(r, c)
        at = place(*key)
        if isinstance(cell, MergedCell):
            rng = next(x for x in wb[got[0]].merged_cells.ranges if got[1] in x)
            sys.exit(f"{at} is part of the merged cells {rng}: only {place(got[0], rng.min_row, rng.min_col)} holds a value. Change that one.")
        now, own = cell.value, b.cells.get(key)
        area = b.areas.get(key)
        if own is not None and own.f is not None:
            print(f"WARNING {at} holds a formula ({own.f}); overwriting it with a number breaks the model's logic. "
                  "Change the input it is built from instead (trace it).")
        if area is not None and area.many:
            sys.exit(f"{at} is filled by {'the data table' if area.tree else 'the array formula'} in {place(got[0], area.r1, area.c1)}, so it can't be typed over by itself. Change an input it is built from.")
        v = typed_value(m_[2], own.v if own is not None and own.f is not None else now)
        shown = own.f if own is not None and own.f is not None else said(now, cell.number_format)
        cell.value = given[key] = v
        said_new = v if isinstance(v, str) and v.startswith("=") else said(v, cell.number_format)
        print(f"set {at}{f' ({called(key)})' if called(key) else ''}: {shown} -> {said_new}")
        if isinstance(v, str) and not v.startswith("=") and (now is None or isinstance(now, (int, float, dt.date))) and not isinstance(now, bool) and now is not None:
            print(f"WARNING {at} held {'a date' if isinstance(now, dt.date) else 'a number'} and now holds a text: formulas that count on it may fail. Write it as {'2026-07-01' if isinstance(now, dt.date) else '0.12 or 12%'}.")
        elif number(v) and "%" not in m_[2] and 1.5 <= abs(v) <= 100 and (not number(now) or abs(now) < 1.5) and ("%" in str(cell.number_format or "") or number(now) and 0 < abs(now) < 1 and is_share(b, own)):
            print(f"  NOTE {m_[2].strip()} means {v:.0%} in this cell{f', which held {now:.4g}' if number(now) else ''}. For {m_[2].strip()}% write {m_[2].strip()}% or {v / 100:g}.")
        elif not isinstance(v, str) and alike(now, v):
            print(f"  {at} held that already.")
        keys.append(key)
    if quick is None or given != quick[0]:
        quick = None
        wb.save(new)
        made, why = recalculated_copy(new, script)
    if made is None:
        sys.exit(f"The changed copy could not be recalculated, so what the change does is not known. {why}.")
    main = [x for x in effect.outputs(b, m) if x.key not in keys]
    fb, (bad0, n0) = checks_flag(b), failing(b)
    if quick:                                                          # the same formulas: only the figures are others
        now_, after = b, m
        value = {**{x.key: read.get(x.key) for x in b.formulas}, **given}
        was = {k: b.cells[k].v for k in value}
        for k, v in value.items():
            b.cells[k].v = v
        ill, fa, (bad1, _) = blamed(b, m), checks_flag(b), failing(b)
        for k, v in was.items():
            b.cells[k].v = v
        va = lambda k: value[k] if k in value else b.cells[k].v if k in b.cells else None
    else:
        now_ = Graph(wb, Values(made, wb), limit=10 ** 9)
        after = Machine(now_, work=False)
        ill, fa, (bad1, _) = blamed(now_, after), checks_flag(now_), failing(now_)
        va = lambda k: now_.cells[k].v if k in now_.cells else None
    touched = resting(m, keys) if quick else resting(m, keys) | resting(after, keys)
    luck = by_chance(b, m) if quick else by_chance(b, m) | by_chance(now_, after)
    vb = lambda k: b.cells[k].v if k in b.cells else None
    formulas = [x.key for x in b.formulas if x.key not in keys]
    changed = [k for k in formulas if not alike(vb(k), va(k))]
    aside = [k for k in changed if k in luck and k not in touched]
    changed = [k for k in changed if k not in luck or k in touched]
    row = lambda k: (place(*k), called(k), said(vb(k), b.cells[k].fmt), said(va(k), b.cells[k].fmt), change(vb(k), va(k), b.cells[k].fmt))
    if main:
        print("\nMain results:")
        same, dark = [x for x in main if alike(x.v, va(x.key))], {k for k, w in ill.items() if w}
        same = [x for x in same if x.key not in dark]
        show(table_of([row(x.key) for x in main if x not in same and x.key not in dark]) + ([f"  not moved: {some((f'{place(*x.key)} = {said(x.v, x.fmt)}' for x in same), 8)}"] if same else []))
    per = Counter(k[0] for k in changed)
    print(f"\n{len(changed)} cells changed{': ' + ', '.join(f'{s} {n}' for s, n in per.most_common(12)) if per else ''}" + (f" and {len(per) - 12} more sheets" if len(per) > 12 else ""))
    if not changed and not touched:
        print("No formula reads what was changed, so nothing follows from it.")
    new_err = [k for k in changed if XC.is_error(va(k)) and not XC.is_error(vb(k))]
    if new_err:
        print("NEW ERRORS: " + some((f"{place(*k)} {va(k)}" for k in new_err), 20))
    gone = [k for k in changed if XC.is_error(vb(k)) and not XC.is_error(va(k))]
    if gone:
        print("No longer an error: " + some((place(*k) for k in gone), 20))
    dim = {k: w for k, w in ill.items() if k in touched and w and k not in new_err}
    if dim:
        print(f"Not known here: {not_known(now_, dim)}.")
    if changed:
        print("\nLargest relative moves:")
        most = sorted(changed, key=lambda k: (-size(vb(k), va(k)), formulas_at(b, k)))
        show(table_of([row(k) for k in most[: a.top]]) + ([f"  and {len(changed) - a.top:,} more"] if len(changed) > a.top else []))
    if aside:
        print(f"\nNot because of the change: {count(len(aside), 'cell')} ({some((place(*k) for k in aside), 5)}) rest{'s' if len(aside) == 1 else ''} on RAND or NOW and move{'s' if len(aside) == 1 else ''} at every calculation.")
    if (n := len([k for k in changed if k in luck])):
        print(f"\n{count(n, 'cell')} above also rest{'s' if n == 1 else ''} on RAND or NOW, so not all of that move is the change's.")
    if a.watch:
        print("\nWatched:")
        rows, (keys_, lost) = [], watched(a.watch, wb)
        for k in keys_[:WATCHED]:
            fmt = b.cells[k].fmt if k in b.cells else ""
            x, y = vb(k), va(k)
            rows.append((place(*k), called(k), said(x, fmt), said(y, fmt), change(x, y, fmt) if not alike(x, y) else "not moved"))
        if rows:
            show(table_of(rows) + ([f"  and {len(keys_) - WATCHED:,} more"] if len(keys_) > WATCHED else []))
        for t in lost:
            print(f"  Not watched: {t} is no cell and no range of this workbook with something in it. Write Sheet!B2 or Sheet!B2:D9; the sheets are {', '.join(wb.sheetnames[:40])}.")
    if fb is not None or fa is not None:
        print(f"\nChecks flag: {fb} -> {fa}" + ("   CHECKS NOW FAIL" if fa == 0 and fb != 0 else ""))
    if bad1 - bad0:
        print("\nCHECKS THAT NOW FAIL: " + some((f"{place(*k)}{f' ({called(k)})' if called(k) else ''}" for k in sorted(bad1 - bad0)), 10))
    elif n0 and fb is None:
        print(f"\nChecks: {'the same ' + str(len(bad1)) + ' of ' + str(n0) + ' fail as before' if bad1 else 'all ' + str(n0) + ' still hold'}")
    if a.o:
        shutil.copy(new, a.o)
        print(f"\nchanged workbook written: {a.o} (formulas only; recalculate before reading values)")


# ---------------------------------------------------------------- cases
def cmd_cases(a):
    from engines.sheets import cases as CA
    path, script, macros = a.model, recalc_script(a.recalc), a.model.lower().endswith(".xlsm")
    wb = opened(path, keep_vba=macros)
    kept = CA.clear(wb)
    if kept is not None:                                               # the sheet of an earlier run is no part of the model
        path = os.path.join(_scratch("ca-"), "model_" + os.path.basename(a.model))
        wb.save(path)
    B = Book(path, script)
    wb = wb if macros else B.wb
    if not B.fresh:
        sys.exit(f"Nothing was written: the workbook can't be recalculated here, so its cases can't be known. {B.why}.")

    def full(changes, at):
        """The result with these inputs in a copy that is recalculated whole."""
        p = os.path.join(_scratch("ca-"), "case.xlsm" if macros else "case.xlsx")
        if any(isinstance(v, dt.date) for v in changes.values()) or patch(path, {x.key: v for x, v in changes.items()}, p) is None:
            was = {x: wb[x.sheet].cell(x.r, x.c).value for x in changes}
            for x, v in changes.items():
                wb[x.sheet].cell(x.r, x.c).value = v
            wb.save(p)
            for x, v in was.items():
                wb[x.sheet].cell(x.r, x.c).value = v
        made, _ = recalculated_copy(p, script)
        seen = load_workbook(made, read_only=True, data_only=True) if made else None
        try:
            return seen and next(seen[at.sheet].iter_rows(min_row=at.r, max_row=at.r, min_col=at.c, max_col=at.c, values_only=True), (None,))[0]
        finally:
            if seen:
                seen.close()
    try:
        S = CA.study(B.graph, Machine(B.graph, seconds=60), json.loads(a.cases), a.result or "", a.limit, full, typed_value)
    except CA.Refused as e:
        sys.exit(f"Nothing was written. {e}")
    name = CA.write(wb, S, kept)
    wb.save(a.o)
    print(CA.words(S) + f"\nAll of it stands on the sheet {name}, with the reasons.")


def formulas_at(b, k):
    return b.sheets.index(k[0]), k[1], k[2]


WATCHED = 60                                                           # cells told one by one; a range can hold thousands


def watched(text, wb):
    """([the cells], [what names none]) of a list with commas in it: cells and ranges. A sheet's name can hold a comma too."""
    def cells(t):
        first, _, last = t.strip().partition(":")
        got = key_of(first, wb.sheetnames)
        end = got if not last or got is None else key_of(last, wb.sheetnames) if "!" in last else key_of(last, [got[0]])
        if got is None or end is None or end[0] != got[0]:
            return []
        (r1, c1), (r2, c2) = coordinate_to_tuple(got[1]), coordinate_to_tuple(end[1])
        if not last:
            return [(got[0], r1, c1)]
        return [(got[0], r, c) for r, c in sorted(wb[got[0]]._cells) if min(r1, r2) <= r <= max(r1, r2) and min(c1, c2) <= c <= max(c1, c2) and wb[got[0]]._cells[r, c].value is not None]
    out, lost, parts, i, joined = [], [], text.split(","), 0, False
    while i < len(parts):
        n = next((n for n in range(i + 1, len(parts) + 1) if cells(",".join(parts[i:n]))), None)
        if n:
            out += cells(",".join(parts[i:n]))
        elif parts[i].strip():
            lost[len(lost) - joined:] = [f"{lost[-1]},{parts[i]}" if joined else parts[i].strip()]
        joined, i = not n, n or i + 1
    return list(dict.fromkeys(out)), lost


# ---------------------------------------------------------------- diff
def content(cell):
    """(is it a formula, what the cell holds): an array formula and a data table with the cells they fill."""
    v = cell.value if cell is not None else None
    if isinstance(v, ArrayFormula):
        return True, f"{{{v.text}}}" + (f" over {v.ref}" if ":" in str(v.ref) else "")
    if isinstance(v, DataTableFormula):
        return True, "=TABLE(" + ",".join(str(x) for x in (v.r1, v.r2) if x) + f") over {v.ref}"
    return isinstance(v, str) and v.startswith("=") and len(v) > 1, None if v == "" else v


def plain_formula(f):
    """A formula without what makes no difference to it: spaces, capitals, the quotes a sheet's name can do without."""
    out = []
    for i, part in enumerate(re.split(r'("(?:[^"]|"")*")', f)):
        if i % 2:
            out.append(part)
            continue
        part = re.sub(r"'([^\W\d][\w.]*)'!", lambda m: m[0] if re.fullmatch(r"(?i)[a-z]{1,3}\d+|r\d*c\d*|r|c", m[1]) else m[1] + "!", part)
        part = re.sub(r"\s+(?=[-+*/^&=<>,;(){}])|(?<=[-+*/^&=<>,;({])\s+|^\s+|\s+$", "", part)
        out.append(re.sub(r"(?i)_xlfn\.|_xlws\.", "", part).upper())
    return "".join(out)


def shifted(old, new):
    """(the line, how many) that were put in (more than nothing) or taken out (less) in the middle of a sheet, or None: {line: its texts}."""
    def lines(d):
        return [d.get(i) for i in range(1, max(d, default=0) + 1)]
    a, b = lines(old), lines(new)
    n = len(b) - len(a)
    if not n or not a or not b:
        return None
    top = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    end = next((i for i, (x, y) in enumerate(zip(reversed(a), reversed(b))) if x != y), min(len(a), len(b)))
    return (top + 1, n) if end >= 2 and top + end >= min(len(a), len(b)) and top < min(len(a), len(b)) else None


def paired(old, new, last):
    """{the line of the new sheet: the same line of the old one} up to the line `last`, by the texts that stand in them, or None where every line kept
    its place. A line whose texts were only changed stays the line between its neighbours, one that went elsewhere is known by texts that no other
    line has, and one without a fellow in the other file is left out."""
    a, b = ([tuple(d.get(i, ())) for i in range(1, max(d, default=0) + 1)] for d in (old, new))
    if a == b:
        return None
    top = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    end = next((i for i, (x, y) in enumerate(zip(reversed(a[top:]), reversed(b[top:]))) if x != y), min(len(a), len(b)) - top)
    p, q = a[top:len(a) - end], b[top:len(b) - end]
    if len(p) * len(q) > 25_000_000:                                   # too long to search: by their place, as before
        return None
    out, left, came = {i: i for i in range(1, top + 1)} | {k: k - len(b) + len(a) for k in range(len(b) - end + 1, last + 1)}, {}, {}
    for word, i, i2, j, j2 in SequenceMatcher(None, p, q, autojunk=False).get_opcodes():
        if word == "equal" or i2 - i == j2 - j:
            out |= {top + j + k + 1: top + i + k + 1 for k in range(i2 - i)}
        else:
            for d, lines, at in ((left, p, range(i, i2)), (came, q, range(j, j2))):
                for k in at:
                    d.setdefault(lines[k], []).append(top + k + 1)
    for t, js in came.items():
        if t and len(js) == len(left.get(t, ())) == 1:
            out[js[0]] = left[t][0]
    return out


def cmd_diff(a):
    X, Y = opened(a.old), opened(a.new)
    sa, sb = [ws.title for ws in X.worksheets], [ws.title for ws in Y.worksheets]
    held = {(w is Y, ws.title): {k: content(c)[1] for k, c in ws._cells.items() if content(c)[1] is not None} for w in (X, Y) for ws in w.worksheets}
    out, came, renamed = [s for s in sa if s not in sb], [s for s in sb if s not in sa], {}
    for s in list(out):
        t = next((t for t in came if held[False, s] and held[False, s] == held[True, t]), None)
        if t:
            print(f"Sheet renamed: {s} is now {t} (the same cells). Formulas that name it are listed as changed.")
            out.remove(s)
            came.remove(t)
            renamed[s] = t
    if out:
        print("Sheets removed: " + ", ".join(out))
    if came:
        print("Sheets added: " + ", ".join(f"{s} ({count(len(held[True, s]), 'filled cell')})" for s in came))
    for s in sa:
        if s in sb and X[s].sheet_state != Y[s].sheet_state:
            print(f"Sheet {s} is now {'shown' if Y[s].sheet_state == 'visible' else 'hidden'}")
    damage, cleared, fchg, ichg, written, moves, pairs = [], [], [], [], 0, [], {}
    for sh in [s for s in sa if s in sb]:
        ca, cb = X[sh]._cells, Y[sh]._cells
        for r, c in sorted(ca.keys() | cb.keys()):
            p, q = ca.get((r, c)), cb.get((r, c))
            (fx, x), (fy, y) = content(p), content(q)
            if x is None and y is None or not fx and not fy and alike(x, y) or fx and fy and x == y:
                continue
            k = place(sh, r, c)
            if fx and fy and plain_formula(x) == plain_formula(y):
                written += 1
            elif fx and y is None:
                cleared.append((k, x, "nothing"))
            elif fx and not fy:
                damage.append((k, x, said(y, q.number_format)))
            elif fx or fy:
                fchg.append((k, x if fx else said(x, p.number_format if p is not None else ""), y))
            else:
                turned = " (a number that is now a text)" if isinstance(x, (int, float)) and isinstance(y, str) and re.fullmatch(r"\s*[-+\d.,%]+\s*", y) else ""
                ichg.append((k, said(x, p.number_format if p is not None else ""), said(y, q.number_format if q is not None else "") + turned))
        for word, i in (("row", 0), ("column", 1)):
            texts = [defaultdict(list), defaultdict(list)]
            for t, cells in zip(texts, (held[False, sh], held[True, sh])):
                for k, v in sorted(cells.items()):
                    if isinstance(v, str) and not v.startswith(("=", "{=")):
                        t[k[i]].append(v)
            pairs[sh, i] = paired(*texts, max((k[i] for k in cb), default=0))
            got = shifted(*texts)
            if got:
                at = letters(got[0]) if i else got[0]
                moves.append(f"{count(abs(got[1]), word)} {'put into' if got[1] > 0 else 'taken out of'} {sh} at {word} {at}: what stands after it only moved, and is listed below cell by cell all the same" + (". The results are compared line by line" if a.values else ""))
    if moves:
        print("It looks as if " + "; ".join(moves) + ".")
    names = named_things(X, Y)
    if names:
        print(f"\nNames and tables changed ({len(names)}): formulas that use them read other cells")
        show(first_of([f"  {t}" for t in names], 20))
    for head, rows, most in ((f"FORMULAS REPLACED BY TYPED VALUES ({len(damage)}): these cells no longer update", damage, 40), (f"FORMULAS CLEARED ({len(cleared)}): these cells are empty now", cleared, 40)):
        if rows:
            print("\n" + head)
            show(first_of([f"  {k}: {x}  ->  {y}" for k, x, y in rows], most))
    for head, rows in ((f"Formulas changed ({len(fchg)})", fchg), (f"Typed values changed ({len(ichg)})", ichg)):
        print("\n" + head)
        show(first_of([f"  {k}: {x}  ->  {y}" for k, x, y in rows], 60))
    if written:
        print(f"{count(written, 'formula')} {'is' if written == 1 else 'are'} only written differently (spaces, capitals).")
    if a.values:
        compare_values(a, X, Y, renamed, out, came, pairs)
    print("\nNot compared: formats, column widths, charts, comments, validation lists and conditional formatting.")


def first_of(lines, n):
    return lines[:n] + ([f"  and {len(lines) - n:,} more"] if len(lines) > n else [])


def named_things(X, Y):
    from engines.sheets.graph import Names
    out = []
    a, b = Names(X), Names(Y)
    for word, p, q in (("name", dict(a), dict(b)), ("name on one sheet", {f"{n} on {s}": v for (s, n), v in a.local.items()}, {f"{n} on {s}": v for (s, n), v in b.local.items()}),
                       ("table", {n: f"{ws.title}!{t.ref}" for n, (ws, t) in a.tables.items()}, {n: f"{ws.title}!{t.ref}" for n, (ws, t) in b.tables.items()})):
        out += [f"{word} {n}: {p.get(n, 'not there')}  ->  {q.get(n, 'gone')}" for n in dict.fromkeys([*p, *q]) if p.get(n) != q.get(n)]
    return out


def compare_values(a, X, Y, renamed, out, came, pairs):
    """The results of both files, recalculated here. renamed: {the sheet's old name: its new one}; pairs: {(sheet, 0 for rows or 1 for columns): the
    lines that paired() found}. What stands on a sheet or in a line of one file only is said."""
    script = recalc_script(a.recalc)
    got = []
    for path, wb in ((a.old, X), (a.new, Y)):
        made, why = recalculated_copy(path, script)
        if made is None:
            print(f"\nThe results were not compared: {os.path.basename(path)} can't be recalculated here. {why}.")
            return
        got.append(Graph(wb, Values(made, wb), limit=10 ** 9))
    p, q = got
    mp, mq = Machine(p, work=False), Machine(q, work=False)
    luck = by_chance(p, mp) | by_chance(q, mq)
    back = {k: {i: j for j, i in got.items()} for k, got in pairs.items() if got is not None}
    now = {}                                                           # the cell in the new file, by its place in the old one
    for x in p.cells.values():
        r, c = (back[x.sheet, i].get(j) if (x.sheet, i) in back else j for i, j in ((0, x.r), (1, x.c)))
        if r and c:
            now[x.key] = (renamed.get(x.sheet, x.sheet), r, c)
    was = {k: p.cells[o] for o, k in now.items()}
    luck |= {now[k] for k in luck if k in now}
    both = [k for x in p.formulas if (k := now.get(x.key)) in q.cells and q.cells[k].f is not None]
    off = [k for k in both if not alike(was[k].v, q.cells[k].v)]
    moved = [k for k in off if k not in luck]
    name = Tracer(q).name
    row = lambda k: (place(*k), name(q.cells[k]), said(was[k].v, was[k].fmt), said(q.cells[k].v, q.cells[k].fmt), change(was[k].v, q.cells[k].v, q.cells[k].fmt))
    main = [x for x in effect.outputs(q, mq) if x.key in was]
    hit = [x for x in main if not alike(was[x.key].v, x.v) and x.key not in luck]
    if main:
        print("\nMain results:" + ("" if hit else " none of them moved"))
        if hit:
            show(table_of([row(x.key) for x in hit]))
    print(f"\nValues that moved after recalculation: {len(moved)}")
    if moved:
        show(table_of([row(k) for k in moved[:40]]) + ([f"  and {len(moved) - 40:,} more"] if len(moved) > 40 else []))
    if (n := len(off) - len(moved)):
        print(f"{count(n, 'cell')} rest{'s' if n == 1 else ''} on RAND or NOW and move{'s' if n == 1 else ''} at every calculation: not compared.")
    dim = {k: w for k, w in blamed(q, mq).items() if w and k in was}
    if dim:
        print(f"Not compared: {not_known(q, dim)}.")
    own = [n for n in (sum(x.key not in now and x.sheet not in out for x in p.formulas), sum(x.key not in was and x.sheet not in came and any((x.sheet, i) in back for i in (0, 1)) for x in q.formulas)) if n]
    if own:
        print(f"Not compared: {count(sum(own), 'result')} in rows or columns that only one of the two files has.")
    alone = [s for s, g in [*((s, p) for s in out), *((s, q) for s in came)] if any(x.sheet == s for x in g.formulas)]
    if alone:
        print(f"Not compared: the results on {some(alone, 6)}, which only one of the two files has.")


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
                if B.typed(c) and B.feeds(c):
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
    gc.disable()                                                       # one job and then the end: looking for garbage among a million cells took a third of it
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--recalc", help="path to the xlsx skill's recalc.py")
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("map"); p.add_argument("model"); p.add_argument("-o"); p.add_argument("--top", type=int, default=25); p.set_defaults(f=cmd_map)
    p = sp.add_parser("trace"); p.add_argument("model"); p.add_argument("cell"); p.add_argument("--down", action="store_true")
    p.add_argument("--depth", type=int, help="levels to show; without it down to the typed inputs, or as far as one reply holds"); p.add_argument("--width", type=int, default=12); p.set_defaults(f=cmd_trace)
    p = sp.add_parser("whatif"); p.add_argument("model"); p.add_argument("--set", action="append", required=True)
    p.add_argument("--watch"); p.add_argument("--top", type=int, default=20); p.add_argument("-o"); p.set_defaults(f=cmd_whatif)
    p = sp.add_parser("cases"); p.add_argument("model"); p.add_argument("--cases", required=True); p.add_argument("--result"); p.add_argument("--limit", type=float, default=0.0)
    p.add_argument("-o", required=True); p.set_defaults(f=cmd_cases)
    p = sp.add_parser("part"); p.add_argument("what"); p.add_argument("model"); p.add_argument("more"); p.add_argument("-o", required=True); p.set_defaults(f=cmd_part)      # for this script itself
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
    sys.stdout.flush()
    sys.stderr.flush()
    atexit._run_exitfuncs()                                            # the scratch folders go
    os._exit(0)                                                        # taking a million cells apart one by one is two seconds for nobody
