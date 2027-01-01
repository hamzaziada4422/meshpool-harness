"""Cells of a workbook by range, the formulas that cannot be right, and the cells that hold errors.

From the owner's Edita DCF run (Dec 2026, docs/dev/EDITA_RUN_PLAN.md, Phase 2): a formula string carried its own
leading "=" into another formula (``(1+='2. Assumptions'!$B$41...)``) and broke four sensitivity tables, which the
agent found and fixed one table at a time; the reader cut the sheet before table B; and no tool listed every error
cell after a recalculation, so about 40 steps went to CSV exports through LibreOffice.

- ``parse_ref("'5. Sensitivities'!A17:F24")`` -> ("5. Sensitivities", "A17:F24")
- ``range_text(forms_ws, vals_ws, "A17:F24")``: the values and the formulas of a range, each distinct formula once.
- ``lint_formula(f, sheets)`` / ``lint_workbook(wb)``: "=" where a value is expected, brackets and quotes that do not
  close, references to sheets that do not exist, #REF! written into a formula.
- ``error_cells(values_wb)`` / ``error_report(...)``: every cell holding #VALUE!, #REF!, #DIV/0!, #NAME?, #N/A,
  #NUM!, #NULL!, or a LibreOffice Err:5xx code, grouped by sheet; the list is capped, the count never is.
- ``compress(["B8", "C8", "B9", "C9"])`` -> ["B8:C9"]

Nothing here runs LibreOffice: the callers recalculate (engines.sheets.qa.recalc) and pass the workbooks in.
"""
from __future__ import annotations

import re

ERRORS = ("#VALUE!", "#REF!", "#DIV/0!", "#NAME?", "#N/A", "#NUM!", "#NULL!", "#SPILL!", "#CALC!", "#GETTING_DATA",
          "Err:")
_CELL = re.compile(r"^\$?([A-Za-z]{1,3})\$?(\d+)$")
_RANGE_OK = re.compile(r"^\$?[A-Za-z]{1,3}\$?\d+(?::\$?[A-Za-z]{1,3}\$?\d+)?$|^\$?[A-Za-z]{1,3}:\$?[A-Za-z]{1,3}$|"
                       r"^\$?\d+:\$?\d+$")
MAX_RANGE_CELLS = 5000


# ------------------------------------------------------------------------------------------------ addresses
def col_index(letters: str) -> int:
    n = 0
    for ch in letters.upper():
        n = n * 26 + ord(ch) - 64
    return n


def col_letter(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def quote_sheet(name: str) -> str:
    """A sheet name as a formula writes it: 'Q''s data' when it needs quotes."""
    return name if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", name) else "'" + name.replace("'", "''") + "'"


def is_range(text: str) -> bool:
    return bool(_RANGE_OK.match(str(text or "").strip()))


def parse_ref(ref: str, sheet: str | None = None) -> tuple[str | None, str]:
    """(sheet or None, "A17:F24") from "'5. Sensitivities'!A17:F24", "Model!B4", "B4" (+ `sheet`). The sheet name
    keeps its own case; the caller matches it to the workbook's sheets."""
    ref = str(ref or "").strip()
    sh, bang, rng = ref.rpartition("!")
    if bang:
        sh = sh.strip()
        if len(sh) >= 2 and sh[0] == sh[-1] == "'":
            sh = sh[1:-1].replace("''", "'")
        return sh or sheet, rng.strip().replace("$", "").upper()
    return sheet, ref.replace("$", "").upper()


def match_sheet(names, want: str | None) -> str | None:
    """The workbook's own name for `want` (sheet names are not case-sensitive in Excel), else None."""
    if want is None:
        return None
    if want in names:
        return want
    low = str(want).strip().lower()
    return next((n for n in names if n.strip().lower() == low), None)


def bounds(rng: str, max_row: int | None = None, max_col: int | None = None) -> tuple[int, int, int, int]:
    """(min_col, min_row, max_col, max_row) of "A17:F24", "B4", "A:C" or "3:5" (whole columns and rows end at the
    sheet's used area)."""
    a, _, b = rng.partition(":")
    b = b or a

    def one(x, end):
        m = re.match(r"^([A-Z]{1,3})?(\d+)?$", x)
        if not m or not (m.group(1) or m.group(2)):
            raise ValueError(f"not a cell range: {rng!r}")
        c = col_index(m.group(1)) if m.group(1) else ((max_col or 1) if end else 1)
        r = int(m.group(2)) if m.group(2) else ((max_row or 1) if end else 1)
        return c, r
    c0, r0 = one(a, False)
    c1, r1 = one(b, True)
    return min(c0, c1), min(r0, r1), max(c0, c1), max(r0, r1)


def compress(coords) -> list[str]:
    """A1 cells as the fewest rectangles, top to bottom: ["B8", "C8", "B9", "C9", "E2"] -> ["E2", "B8:C9"]."""
    cells = set()
    for c in coords:
        m = _CELL.match(str(c).replace("$", ""))
        if m:
            cells.add((int(m.group(2)), col_index(m.group(1))))
    runs: dict = {}                                   # row -> [(c0, c1)]
    for r in sorted({r for r, _ in cells}):
        cols = sorted(c for rr, c in cells if rr == r)
        start = prev = cols[0]
        for c in cols[1:] + [None]:
            if c is not None and c == prev + 1:
                prev = c
                continue
            runs.setdefault(r, []).append((start, prev))
            if c is not None:
                start = prev = c
    rects = []                                        # (r0, r1, c0, c1): a run carried down while the next row repeats it
    open_: dict = {}
    for r in sorted(runs):
        nxt = {}
        for run in runs[r]:
            if run in open_ and open_[run][1] == r - 1:
                nxt[run] = (open_[run][0], r)
            else:
                nxt[run] = (r, r)
        for run, (a, b) in open_.items():
            if run not in nxt or nxt[run][0] != a:
                rects.append((a, b, run[0], run[1]))
        open_ = nxt
    rects += [(a, b, run[0], run[1]) for run, (a, b) in open_.items()]
    rects.sort()
    out = []
    for r0, r1, c0, c1 in rects:
        tl = f"{col_letter(c0)}{r0}"
        out.append(tl if (r0, c0) == (r1, c1) else f"{tl}:{col_letter(c1)}{r1}")
    return out


def cell_list(coords, cap: int = 12) -> str:
    """"B8:F13, B29, B41" for a set of cells: rectangles, at most `cap` of them, then how many cells are left."""
    parts = compress(coords)
    n = len({str(c).replace("$", "").upper() for c in coords})
    if len(parts) <= cap:
        return ", ".join(parts)
    shown = parts[:cap]
    in_shown = 0
    for p in shown:
        if ":" in p:
            c0, r0, c1, r1 = bounds(p)
            in_shown += (c1 - c0 + 1) * (r1 - r0 + 1)
        else:
            in_shown += 1
    return ", ".join(shown) + f" and {max(0, n - in_shown)} more cell(s)"


# ------------------------------------------------------------------------------------------------ values
def is_error(v) -> bool:
    """An error value, and not a text about one ("#DIV/0! in the low case")."""
    return isinstance(v, str) and v.startswith(ERRORS) and (v in ERRORS or v.startswith("Err:") and v[4:].isdigit())


def meant_na(bad: dict, typed: set) -> set:
    """The cells where somebody typed #N/A for a figure that isn't there yet, the first days of a moving average: no error leaves their line. One that reaches a
    total or another line is a gap in the workbook. bad: {(sheet, "B7"): the cells it reads} of every cell that shows an error; typed: those where #N/A is typed."""
    back: dict = {}
    for at, reads in bad.items() if typed else ():
        for k in reads:
            if k in bad:
                back.setdefault(k, set()).add(at)
    out = set()
    for one in typed:
        seen, todo = {one}, [one]
        while todo:
            new = back.get(todo.pop(), set()) - seen
            seen |= new
            todo += new
        cells = [(s, *_CELL.match(a).groups()) for s, a in seen]
        if len({s for s, _, _ in cells}) == 1 and 1 in (len({c for _, c, _ in cells}), len({r for _, _, r in cells})):
            out.add(one)
    return out


def show(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float):
        return f"{v:.10g}"
    s = str(v).replace("\n", " ").replace("|", "\\|")
    return s if len(s) <= 80 else s[:77] + "..."


def _r1c1(formula: str, row: int, col: int) -> str:
    """The formula with each relative A1 reference written relative to its cell: a formula copied across or down
    gives the same string in every cell it was copied to. Text in quotes is left alone."""
    def sub(m):
        if m.group(1) or m.group(2) is None:          # a sheet-name prefix or a function name: as it is
            return m.group(0)
        cabs, cl, rabs, rw = m.group(2), m.group(3), m.group(4), m.group(5)
        cc = f"C{col_index(cl)}" if cabs else f"C[{col_index(cl) - col}]"
        rr = f"R{rw}" if rabs else f"R[{int(rw) - row}]"
        return rr + cc
    parts = re.split(r'("(?:[^"]|"")*"|\'(?:[^\']|\'\')*\')', formula)
    rx = re.compile(r"([A-Za-z_][A-Za-z0-9_.]*\()|(?<![A-Za-z0-9_.])(\$?)([A-Z]{1,3})(\$?)(\d+)(?![A-Za-z0-9_(])")
    return "".join(x if i % 2 else rx.sub(sub, x) for i, x in enumerate(parts))


def range_text(fws, vws, rng: str, *, values_note: str = "", formula_cap: int = 0) -> str:
    """The values of a range as a table (row numbers and column letters as in Excel), then its formulas: each
    distinct formula in full once, with the cells it was copied to. `fws` holds the formulas (openpyxl, not
    data_only), `vws` the values (data_only, or None when there are none). formula_cap > 0 shortens each formula
    to that many characters (the full text is then in an overflow file the caller writes)."""
    c0, r0, c1, r1 = bounds(rng, getattr(fws, "max_row", None), getattr(fws, "max_column", None))
    if (c1 - c0 + 1) * (r1 - r0 + 1) > MAX_RANGE_CELLS:
        raise ValueError(f"{rng} has {(c1 - c0 + 1) * (r1 - r0 + 1):,} cells; ask for at most {MAX_RANGE_CELLS:,} "
                         "at a time")
    head = ["row"] + [col_letter(c) for c in range(c0, c1 + 1)]
    rows, groups, order = [head], {}, []
    for r in range(r0, r1 + 1):
        line = [str(r)]
        for c in range(c0, c1 + 1):
            cell = fws.cell(r, c)
            f = cell.value
            v = vws.cell(r, c).value if vws is not None else None
            is_f = isinstance(f, str) and f.startswith("=") and len(f) > 1 and getattr(cell, "data_type", "f") != "s"    # "s": written as text
            if is_f:
                key = _r1c1(f, r, c)
                if key not in groups:
                    groups[key] = (f"{col_letter(c)}{r}", f, [])
                    order.append(key)
                else:
                    groups[key][2].append(f"{col_letter(c)}{r}")
                line.append(show(v) if v is not None else "(no value)")
            else:
                line.append(show(v if v is not None else "(no value)" if hasattr(f, "ref") else f))      # an array formula or a what-if table
        rows.append(line)
    out = []
    if values_note:
        out.append(values_note)
    out.append("| " + " | ".join(rows[0]) + " |\n|" + "---|" * len(rows[0]))
    out += ["| " + " | ".join(x) + " |" for x in rows[1:]]
    if order:
        out.append(f"\nFormulas ({sum(1 + len(groups[k][2]) for k in order)} cells, {len(order)} distinct; a cell "
                   "listed under another holds the same formula copied there, its references shifted):")
        for k in order:
            first, f, more = groups[k]
            text = f if not formula_cap or len(f) <= formula_cap else f[:formula_cap] + f" ... ({len(f):,} characters)"
            out.append(f"{first}: {text}")
            if more:
                out.append(f"  also {cell_list(more, 20)}")
    else:
        out.append("\nNo formulas in this range.")
    return "\n".join(out)


# ------------------------------------------------------------------------------------------------ formula lint
_AFTER_VALUE_EXPECTED = {"start", "op", "open", "sep"}


def lint_formula(formula: str, sheets=None) -> list[dict]:
    """What cannot be right in one formula: [{"kind", "pos", "detail"}]. kind is stray_equals (an "=" where a value
    is expected: after the leading "=", an operator, "(" or ","; "A1=B1", "<=" and ">=" are comparisons and pass),
    unbalanced_brackets, unclosed_quote, missing_sheet (needs `sheets`) or ref_error (#REF! written in the formula).
    Text in double quotes is never read as formula."""
    f = str(formula or "")
    if not f.startswith("=") or len(f) < 2:
        return []
    known = {str(s).strip().lower() for s in sheets} if sheets is not None else None
    out: list[dict] = []
    stack: list[tuple[str, int]] = []
    prev, i, n = "start", 1, len(f)

    def add(kind, pos, detail):
        out.append({"kind": kind, "pos": pos, "detail": detail})

    def sheet_ref(name, pos):
        if known is None or not name or "[" in name or "\\" in name or "/" in name:
            return
        for one in name.split(":"):                       # 'Q1:Q3'!B1 reads the sheets from Q1 to Q3; no sheet's name holds a colon
            if one.strip().lower() not in known:
                add("missing_sheet", pos, f"refers to sheet {quote_sheet(one)}, which this workbook does not have")
    while i < n:
        ch = f[i]
        if ch == '"':
            j = i + 1
            while j < n:
                if f[j] == '"':
                    if j + 1 < n and f[j + 1] == '"':
                        j += 2
                        continue
                    break
                j += 1
            if j >= n:
                add("unclosed_quote", i, 'a text in double quotes is not closed (a " is missing)')
                break
            i, prev = j + 1, "operand"
            continue
        if ch == "'":
            j = i + 1
            while j < n:
                if f[j] == "'":
                    if j + 1 < n and f[j + 1] == "'":
                        j += 2
                        continue
                    break
                j += 1
            if j >= n:
                add("unclosed_quote", i, "a quoted sheet name is not closed (a ' is missing)")
                break
            name = f[i + 1:j].replace("''", "'")
            if j + 1 < n and f[j + 1] == "!" and not (i > 1 and f[i - 1] == "]"):
                sheet_ref(name, i)
            i, prev = j + 1, "operand"
            continue
        if ch == "[":
            depth, j = 1, i + 1
            while j < n and depth:
                depth += {"[": 1, "]": -1}.get(f[j], 0)
                j += 1
            if depth:
                add("unbalanced_brackets", i, "a [ is not closed")
                break
            i, prev = j, "operand"
            continue
        if ch in "({":
            stack.append((ch, i))
            i, prev = i + 1, "open"
            continue
        if ch in ")}":
            want = "(" if ch == ")" else "{"
            if not stack or stack[-1][0] != want:
                add("unbalanced_brackets", i, f"a {ch} closes nothing (one {ch} too many, or a {want} missing before it)")
            else:
                stack.pop()
            i, prev = i + 1, "close"
            continue
        if ch in ",;":
            i, prev = i + 1, "sep"
            continue
        if ch in "<>":
            j = i + 1
            if j < n and (f[j] == "=" or (ch == "<" and f[j] == ">")):
                j += 1
            if prev in _AFTER_VALUE_EXPECTED:
                add("stray_equals" if "=" in f[i:j] else "operator", i,
                    f"comparison {f[i:j]!r} where a value is expected")
            i, prev = j, "op"
            continue
        if ch == "=":
            if prev in _AFTER_VALUE_EXPECTED:
                before = f[max(1, i - 12):i]
                add("stray_equals", i, "'=' where a value is expected" + (f", after {before!r}" if before else
                    " right after the leading '='") + "; a formula has one '=' at its start (one pasted into "
                    "another formula brings its own '=' with it)")
            i, prev = i + 1, "op"
            continue
        if ch in "+-*/^&@":
            i, prev = i + 1, "op"
            continue
        if ch == "%":
            i += 1
            continue
        if ch == "#":
            m = re.match(r"#(?:REF!|N/A|NAME\?|VALUE!|DIV/0!|NUM!|NULL!)", f[i:], re.I)
            if m and m.group(0).upper() == "#REF!":
                add("ref_error", i, "#REF! is written into the formula: a reference it used was deleted")
            i, prev = i + (len(m.group(0)) if m else 1), "operand"
            continue
        if ch.isspace():
            i += 1
            continue
        j = i                                          # a name, a number or a reference
        while j < n and (f[j].isalnum() or f[j] in "_.$\\:" or ord(f[j]) > 127):
            j += 1
        if j == i:
            i += 1
            continue
        word = f[i:j]
        if j < n and f[j] == "!" and not (i > 1 and f[i - 1] == "]"):
            sheet_ref(word.split(":")[-1], i)
            j += 1
        i, prev = j, "operand"
    for ch, pos in stack:
        add("unbalanced_brackets", pos, f"a {ch} is never closed")
    return out


def excerpt(formula: str, pos: int, width: int = 36) -> str:
    """The formula around `pos`, with the spot marked: ...$F$20*(1+ >>=('2. Assumptions'!$B$41...  Short formulas
    are shown whole."""
    f = str(formula)
    if len(f) <= 2 * width + 20:
        return f[:pos] + " >>" + f[pos:]
    a, b = max(0, pos - width), min(len(f), pos + width)
    return ("..." if a else "") + f[a:pos] + " >>" + f[pos:b] + ("..." if b < len(f) else "")


TEXT_REF = re.compile(r"^(?:'((?:[^']|'')+)'|([A-Za-z_][\w.]*))!(\$?[A-Z]{1,3}\$?\d{1,7})$")
LISTING_SHEET = re.compile(r"source|check|audit|note|log|map|index|content|read ?me", re.I)
LISTING_LABEL = re.compile(r"source|\bcell\b|\bref|location|where|link to|reads from", re.I)


def text_ref(value, sheetnames) -> str | None:
    """A reference typed as text where a formula belongs (0.0.35 live DCF: the Cover's value per share read
    'Valuation!$B$58' and showed no number): the formula it should be, "=Valuation!$B$58", when the whole text is a cell
    of a sheet in this workbook; None otherwise."""
    if not isinstance(value, str):
        return None
    t = value.strip()
    m = TEXT_REF.match(t)
    if not m:
        return None
    sh = (m.group(1) or "").replace("''", "'") or m.group(2)
    return "=" + t if sh.lower() in {str(n).lower() for n in sheetnames} else None


def text_ref_cells(cells: dict, names, unsure: dict | None = None) -> dict:
    """{(row, column): the formula that belongs there} of the references typed as text on one sheet, `cells` being {(row, column): what the cell holds}.
    A figure has a name on its left. Where the reference stands first in its row it is a list of cells (which were changed, where a figure comes from), and
    so it is in a row or a column labelled source, cell or location. A column that holds nothing but references under its heading may be such a list or the
    results of a cover: under "Value", "EUR" or 2026 the figures belong there. Under any other heading, or below a title like "Where each figure stands",
    the text stays and the cells go to `unsure`, to be asked about (1 Jan 2027: a cover went out with Valuation!$B$4 for its equity value, without a word)."""
    hits = {at: f for at, v in cells.items() if (f := text_ref(v, names))}
    if not hits:
        return {}
    rows: dict = {}
    columns: dict = {}
    for (r, c), v in sorted(cells.items()):
        if v is not None and str(v).strip():
            rows.setdefault(r, {})[c] = v
            columns.setdefault(c, {})[r] = v
    text = lambda v: isinstance(v, str) and not v.startswith("=")  # noqa: E731
    words = {r: [(c, v) for c, v in rows[r].items() if text(v)] for r in {at[0] for at in hits}}
    named = {r: min((c for c, _ in row if (r, c) not in hits), default=None) for r, row in words.items()}
    listing = {r: bool(row and row[0][0] <= 3 and LISTING_LABEL.search(row[0][1])) for r, row in words.items()}
    out = {}
    for c in sorted({at[1] for at in hits}):                     # what is true of a whole column is worked out once: a list has thousands of lines
        top, *rest = columns[c].items()
        head = top[1] if (top[0], c) not in hits else None
        listed = head is not None and len(rest) > 1 and all((r, c) in hits for r, _ in rest)
        here = head is not None and text(head) and LISTING_LABEL.search(head)
        figures = not listed or _of_figures(head) and not any(text(v) and LISTING_LABEL.search(v) for q in rows if q < top[0] for v in rows[q].values())
        for r in (r for r in columns[c] if (r, c) in hits):
            if named[r] is None or named[r] > c or here or listing[r]:
                continue
            if figures:
                out[r, c] = hits[r, c]
            elif unsure is not None:
                unsure[r, c] = hits[r, c]
    return out


_FIGURES = frozenset("value values amount amounts valeur valeurs montant montants wert werte betrag beträge القيمة قيمة المبلغ مبلغ".split())


def _of_figures(head) -> bool:
    """A heading that says figures stand under it, and not where they are: "Value", "Amount (EUR m)", "USD", 2026."""
    from engines.sheets.words import money_unit, period
    if not isinstance(head, str) or head.startswith("="):              # a year or a date, typed or worked out
        return True
    return re.sub(r"\([^)]*\)|[:,]", " ", str(head)).strip().lower() in _FIGURES or period(head) is not None or len(head) <= 24 and money_unit(head) is not None


def text_refs(wb, unsure: dict | None = None) -> list[tuple[str, str, str, str]]:
    """[(sheet, cell, text, formula)] of every reference typed as text in an openpyxl workbook loaded with formulas.
    A tab that lists where things are (Sources, Checks, Notes) may name a cell as text on purpose, and is left out.
    `unsure` takes {sheet: [(row, column)]} of those that may be a list of cells or figures that don't show."""
    out = []
    names = list(wb.sheetnames)
    for ws in wb.worksheets:
        if not hasattr(ws, "iter_rows") or LISTING_SHEET.search(ws.title):
            continue
        linked = {at for at, c in ws._cells.items() if (link := getattr(c, "hyperlink", None)) and c.value in (link.location, link.target)}      # openpyxl shows an empty cell's link as its text
        if any(isinstance(c.value, str) and at not in linked and text_ref(c.value, names) for at, c in ws._cells.items()):
            asked: dict = {}
            got = text_ref_cells({at: c.value for at, c in ws._cells.items() if at not in linked}, names, asked)
            if asked and unsure is not None:
                unsure[ws.title] = sorted(asked)
            out += [(ws.title, ws._cells[at].coordinate, ws._cells[at].value.strip(), f) for at, f in sorted(got.items())]
    return out


def lint_workbook(wb, cap: int = 0) -> list[dict]:
    """Every formula of an openpyxl workbook (loaded with formulas) that lint_formula finds wrong:
    [{"sheet", "cell", "kind", "pos", "detail", "formula"}], one per problem, top to bottom. cap > 0 stops early."""
    names = list(wb.sheetnames)
    out = []
    for ws in wb.worksheets:
        if not hasattr(ws, "iter_rows"):
            continue
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                if not (isinstance(v, str) and v.startswith("=")):
                    continue
                for p in lint_formula(v, names):
                    out.append({"sheet": ws.title, "cell": c.coordinate, "formula": v, **p})
                    if cap and len(out) >= cap:
                        return out
    for sh, cell, text, f in text_refs(wb):
        out.append({"sheet": sh, "cell": cell, "formula": text, "kind": "text_reference", "pos": 0,
                    "detail": f"a reference typed as text, so the cell shows no number: write the formula {f}"})
        if cap and len(out) >= cap:
            break
    return out


KIND_WORDS = {"stray_equals": "'=' inside a formula where a value is expected",
              "unbalanced_brackets": "brackets that do not pair up",
              "unclosed_quote": "a quote that is not closed",
              "missing_sheet": "a reference to a sheet that does not exist",
              "ref_error": "#REF! written into the formula",
              "operator": "an operator where a value is expected",
              "text_reference": "a cell reference typed as text where a formula belongs"}


def lint_groups(findings: list[dict]) -> list[dict]:
    """Findings grouped by (sheet, kind): [{"sheet", "kind", "cells", "examples": [(cell, detail, excerpt)]}], at most
    three examples each, with different details first."""
    groups: dict = {}
    for x in findings:
        g = groups.setdefault((x["sheet"], x["kind"]), {"sheet": x["sheet"], "kind": x["kind"], "cells": [],
                                                         "examples": [], "_seen": set()})
        if x["cell"] not in g["cells"]:
            g["cells"].append(x["cell"])
        key = x["detail"]
        if key not in g["_seen"] and len(g["examples"]) < 3:
            g["_seen"].add(key)
            g["examples"].append((x["cell"], x["detail"], excerpt(x["formula"], x["pos"])))
    for g in groups.values():
        g.pop("_seen")
    return list(groups.values())


def lint_lines(findings: list[dict], cap: int = 12) -> list[str]:
    """One line per (sheet, kind) group with every cell (as ranges) and the formula text around the problem."""
    lines = []
    for g in lint_groups(findings)[:cap]:
        sh = quote_sheet(g["sheet"])
        ex = "; ".join(f"{sh}!{c}: {d}: {e}" for c, d, e in g["examples"])
        lines.append(f"{sh}!{cell_list(g['cells'], 12)} ({len(g['cells'])} cell(s)): {KIND_WORDS.get(g['kind'], g['kind'])}. {ex}")
    return lines


def lint_report(findings: list[dict], cap: int = 12) -> str:
    if not findings:
        return ""
    cells = {(x["sheet"], x["cell"]) for x in findings}
    lines = lint_lines(findings, cap)
    groups = len(lint_groups(findings))
    more = f"\n... and {groups - cap} more group(s)" if groups > cap else ""
    return (f"Formula problems in {len(cells)} cell(s) (fix the cause once: cells listed together share it):\n- "
            + "\n- ".join(lines) + more)


# ------------------------------------------------------------------------------------------------ error scan
def error_cells(values_wb) -> dict:
    """{sheet: [(cell, error text)]} of every cell whose value is an error, in sheet order, top to bottom."""
    out: dict = {}
    for ws in values_wb.worksheets:
        if not hasattr(ws, "iter_rows"):
            continue
        for row in ws.iter_rows():
            for c in row:
                if is_error(c.value):
                    out.setdefault(ws.title, []).append((c.coordinate, str(c.value)))
    return out


def unknown_functions(formula) -> list[str]:
    """The functions of a formula that a calculator other than Excel may not know: an add-in's or a company's own (BDP),
    the data model's (CUBEVALUE), and those newer than the 2007 list ("_xlfn.": XLOOKUP, STOCKHISTORY)."""
    return list(dict.fromkeys(n.replace("_XLFN.", "").replace("_XLWS.", "") for n in _not_in_2007(formula)))


def own_functions(formula) -> list[str]:
    """Those of them that Excel does not have either: an add-in's, a company's own, or a misspelled one. A newer Excel
    function stands in the file with "_xlfn."; without it Excel shows #NAME? too."""
    return [n for n in dict.fromkeys(_not_in_2007(formula)) if not n.startswith(("_XLFN.", "_XLWS.", "CUBE"))]


def _not_in_2007(formula) -> list[str]:
    from openpyxl.formula import Tokenizer
    from openpyxl.utils import FORMULAE
    f = str(getattr(formula, "text", formula) or "")
    if not f.startswith("="):
        return []
    try:
        got = [t.value[:-1].upper() for t in Tokenizer(f).items if t.type == "FUNC" and t.subtype == "OPEN"]
    except Exception:  # noqa: BLE001 - a formula it cannot take apart
        return []
    return [n for n in got if n not in FORMULAE or n.startswith("CUBE")]


def cells_text(keys, cap: int = 6) -> str:
    """"Data!C22:C23, C27" for {(sheet, cell)}."""
    by: dict = {}
    for sh, c in sorted(keys):
        by.setdefault(sh, []).append(c)
    return "; ".join(f"{quote_sheet(sh)}!{cell_list(cs, cap)}" for sh, cs in list(by.items())[:4])


def _spilled(ws) -> dict:
    """{cell: the formula that fills it} for the cells of a sheet that an array formula fills beside its own."""
    from openpyxl.utils import get_column_letter, range_boundaries
    out = {}
    for row in ws.iter_rows():
        for c in row:
            ref = getattr(c.value, "ref", None)
            if ref and getattr(c.value, "text", None) and ":" in ref:
                c1, r1, c2, r2 = range_boundaries(ref)
                if (r2 - r1 + 1) * (c2 - c1 + 1) <= 100_000:
                    out.update({f"{get_column_letter(k)}{r}": c.value for r in range(r1, r2 + 1) for k in range(c1, c2 + 1)})
    return out


def _not_known_here(formula, error: str) -> list[str]:
    """The functions of a formula that this error comes from, when it says that LibreOffice does not know them. #NAME? says so by itself; a
    LAMBDA or FILTER it can't work out can show #VALUE!, which means a mistake as well, so there the function is tried."""
    if error == "#NAME?":
        return unknown_functions(formula)
    if error != "#VALUE!":
        return []
    from meshpool_harness import xl_functions
    return [fn for fn in xl_functions.newer(formula) if xl_functions.works(fn) is False]


def _unknown_note(errs: dict, forms) -> tuple[dict, str]:
    """(errs without the cells whose error comes from a function only Excel knows, the line about those cells)."""
    rest, cells, fns = {}, set(), []
    for sh, rows in errs.items():
        spilled = _spilled(forms[sh]) if sh in forms.sheetnames else {}
        for c, e in rows:
            fn = _not_known_here(spilled.get(c, forms[sh][c].value), e) if sh in forms.sheetnames else []
            if fn:
                cells.add((sh, c))
                fns += fn
            else:
                rest.setdefault(sh, []).append((c, e))
    if not cells:
        return errs, ""
    return rest, (f"Not calculated here: {cells_text(cells)} use{'s' if len(cells) == 1 else ''} "
                  f"{', '.join(dict.fromkeys(fns))}, which LibreOffice does not know. If the name is spelled right (an "
                  "add-in, a company's own function, a newer Excel function), leave the formula as it is: Excel "
                  "calculates it. Cells that read it show an error here for the same reason.")


def error_report(errs: dict, cap: int = 40, forms=None) -> str:
    """"Error cells after recalculation: 37 in 2 sheets" and, per sheet, each error with its cells as ranges. The
    count is always the full count; at most `cap` ranges are listed in all."""
    if forms is not None:
        errs, note = _unknown_note(errs, forms)
        if note:
            return (error_report(errs, cap) + "\n" if errs else "") + note
    total = sum(len(v) for v in errs.values())
    if not total:
        return "Error cells after recalculation: none."
    lines = [f"Error cells after recalculation: {total} in {len(errs)} sheet(s). Each one breaks every formula that "
             "reads it; fix the first cause and recalculate:"]
    left = cap
    for sh, cells in errs.items():
        by: dict = {}
        for c, e in cells:
            by.setdefault(e, []).append(c)
        parts = []
        for e, cs in by.items():
            if left <= 0:
                parts.append(f"{e} x{len(cs)}")
                continue
            rr = compress(cs)
            shown = rr[:left]
            left -= len(shown)
            parts.append(f"{e} in {', '.join(shown)}" + (f" and {len(rr) - len(shown)} more range(s)"
                                                          if len(rr) > len(shown) else "") + f" ({len(cs)} cell(s))")
        lines.append(f"- {quote_sheet(sh)} ({len(cells)}): " + "; ".join(parts))
    return "\n".join(lines)
