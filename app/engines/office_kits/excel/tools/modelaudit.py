#!/usr/bin/env python3
"""modelaudit: the audit of any Excel model (yours, a client's, or one you just built), from the command line.

usage: modelaudit.py MODEL.xlsx [--no-recalc] [--sheets Model,Inputs] [--strict] [--input-color HEX] [--link-color HEX]

What is wrong comes from the app's own audit (engines/sheets/audit.py): each fault with its cell, its repair and what it does to the main results,
the largest first; then questions, what was checked and what was not. This file adds how the workbook is built and how it looks, measured by the
file's own habits and never counted as wrong:
  HARDCODE     a number typed inside a formula (=B5*1.05)
  COLOR        a typed input, a link or a formula in another colour than the file gives most of them
  FORMAT       a computed figure in the General format where most have a format
  VOLATILE     OFFSET, INDIRECT, NOW, TODAY, RAND (slow, hard to audit)
  UNSUPPORTED  a function newer than Excel 2007 that the LibreOffice in use doesn't calculate, by trying it
  PLUG         a row labelled plug, balancing figure, unclassified, other adjustment, rounding difference or tolerance
               holding a typed number other than zero, or a difference that forces a check to zero
Prints AUDIT CLEAN when no fault is found. Exit code 1 with --strict when there is one, 2 when the file could not be checked.
"""
import argparse, os, re, sys
from collections import Counter, defaultdict

APP = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".."))
if APP not in sys.path:
    sys.path.append(APP)                    # the findings are the app's own

from openpyxl import load_workbook

REF = re.compile(r"(\$?)([A-Z]{1,3})(\$?)(\d+)(?![\d(])")
SHEETREF = re.compile(r"(?:'[^']+'|[A-Za-z_][\w. ]*)!")
NUMLIT = re.compile(r"(?<![A-Za-z$_\d.])(\d+\.\d+|\d+)(?![\d.(])")
ALLOWED_LITERALS = {0, 1, 2, 3, 4, 5, 12, 100, 365, 360, 1000, 0.5, 0.000001, 0.001, 365.25, 1e6, 1e9}   # days in a year, unit scales
VOLATILE = ("OFFSET(", "INDIRECT(", "NOW(", "TODAY(", "RAND(", "RANDBETWEEN(")


def strip_strings(f):
    return re.sub(r'"[^"]*"', '""', f)


def _greenish(col):
    """Any clearly green font counts as the link colour (builders use 008000, 007A33, 00B050...)."""
    try:
        r, g, b = (int(col[-6:][i:i + 2], 16) for i in (0, 2, 4))
    except (TypeError, ValueError):
        return False
    return g >= 0x50 and g > r + 0x30 and g > b + 0x20


def color_of(cell):
    c = cell.font.color
    if c is None or c.type != "rgb" or not isinstance(c.rgb, str):
        return None
    return c.rgb.upper()


PLUG_LABEL = re.compile(r"(?i)\bplug(?:s|ged)?\b|\bbalancing\s+(?:figure|item|amount|line)s?\b|\bunclassified\b|"
                        r"\bother\s+adjustments?\b|\brounding\s+differences?\b|\btolerance\b|\bfudge\b")
# Lines a filed statement prints under these words: a typed figure with its page (a cell note), or on a tab of the
# statements as printed (Spread, Notes), is the report's own line, not a plug.
PRINTED_LABEL = re.compile(r"(?i)\bunclassified\b|\bother\s+adjustments?\b")
PRINTED_TAB = re.compile(r"(?i)^(?:spread|notes?\b)")
_DIFF = re.compile(r"(?:\$?[A-Z]{1,3}\$?\d+|\b[A-Za-z_][\w.]*)\s*\)?\s*-\s*\(?\s*(?:'[^']+'!|[A-Za-z_][\w.]*!)?"
                   r"(?:\$?[A-Z]{1,3}\$?\d+|[A-Za-z_][\w.]*)", re.I)


def _plug_rows(wb, vals, sheets):
    """PLUG findings: a row labelled as a plug or a fudge (plug, balancing figure, unclassified, other adjustment,
    rounding difference, tolerance) that holds a typed number other than zero, or a formula that takes one total from
    another (the difference that forces a check to zero). A plug formula whose computed value is zero is left alone.
    0.0.36: a hand-built DCF carried an "Other adjustment (plug)" row that made its balance check pass."""
    out = []
    for name in sheets:
        if name not in wb.sheetnames:
            continue
        ws = wb[name]
        for row in ws.iter_rows():
            label = " ".join(str(c.value) for c in row[:3] if isinstance(c.value, str) and not c.value.startswith("="))
            if not label or not PLUG_LABEL.search(label):
                continue
            printed = PRINTED_LABEL.search(label) and not PLUG_LABEL.search(PRINTED_LABEL.sub("", label))
            if printed and PRINTED_TAB.match(name.strip()):
                continue
            for c in row:
                v = c.value
                if printed and c.comment is not None:
                    continue
                if isinstance(v, (int, float)) and not isinstance(v, bool) and v != 0:
                    out.append(f"{name}!{c.coordinate}: typed {v} on a row labelled {label[:50]!r}: a plug, not a "
                               "figure from a source")
                    break
                if isinstance(v, str) and v.startswith("=") and _DIFF.search(strip_strings(v)[1:]):
                    got = vals[name][c.coordinate].value if vals is not None and name in vals.sheetnames else None
                    if isinstance(got, (int, float)) and not isinstance(got, bool) and got == 0:
                        continue
                    out.append(f"{name}!{c.coordinate}: {v[:60]} on a row labelled {label[:50]!r}: a difference that "
                               "forces a check to zero")
                    break
    return out


PURE_LINK = re.compile(r"=-?(?:'[^']+'|[A-Za-z_][\w.]*)!\$?[A-Z]{1,3}\$?\d+")
MOST = 0.6                                  # a colour or a format is a habit of the file when this share follows it


def _not_here(wb, sheets):
    """UNSUPPORTED lines: the cells with a function that this computer's LibreOffice doesn't calculate, or couldn't be asked about. Which ones is
    tried on that LibreOffice (meshpool_harness/xl_functions.py), never read from a list: a list is wrong after the next update."""
    try:
        from meshpool_harness import xl_functions
    except ImportError:                                     # the kit copied out of the app
        return ["newer functions were not looked for: this copy of the kit stands outside meshpool"]
    out, known = [], {}
    for name in sheets:
        for row in wb[name].iter_rows():
            for c in row:
                for f in xl_functions.newer(c.value):
                    if f not in known:
                        known[f] = xl_functions.works(f)
                    if known[f] is None:
                        out.append(f"{name}!{c.coordinate}: {f} could not be tried here, so its figure is not checked")
                    elif not known[f]:
                        out.append(f"{name}!{c.coordinate}: {f} is not calculated here, so its figure is not checked. Excel calculates it when it is new enough")
    return out


def _is_formula(c):
    return isinstance(c.value, str) and c.value.startswith("=")


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _hex(color):
    return color[-6:] if color and color[-6:] != "000000" else None


def _habit(cells, given):
    """The colour that these cells have as a rule, or `given`; None when the file has no such rule."""
    if given:
        return given.upper()[-6:]
    top = Counter(_hex(color_of(c)) for c in cells).most_common(1)
    return top[0][0] if top and top[0][0] and top[0][1] >= max(3, MOST * len(cells)) else None


def _colors(wb, sheets, a):
    """COLOR findings by the file's own habits: a file whose inputs are black has no black input to report."""
    from engines.sheets.graph import assumed
    heads, belongs = assumed(wb, heads=True), assumed(wb)
    inputs, links, formulas = [], [], []
    for name in sheets:
        for c in wb[name]._cells.values():
            if _is_formula(c):
                formulas.append(c)
                if PURE_LINK.fullmatch(c.value.strip()):
                    links.append(c)
            elif _is_number(c.value) and (name, c.row, c.column) in belongs and (name, c.row, c.column) not in heads:
                inputs.append(c)            # a year above a column is no input
    out = []
    typed, link = _habit(inputs, getattr(a, "input_color", None)), _habit(links, getattr(a, "link_color", None))
    if typed:
        out += [(c, f"typed number {c.value} is not in the colour of the other inputs") for c in inputs if _hex(color_of(c)) != typed]
    if link and link != typed:
        out += [(c, "link to another sheet is not in the colour of the other links") for c in links if _hex(color_of(c)) not in (link, typed) and not (_greenish(link) and _greenish(color_of(c)))]
    blue = [c for c in formulas if _hex(color_of(c)) in ({typed} if typed else {"0000FF"})]
    if blue and 2 * len(blue) < len(formulas):
        out += [(c, "formula in the colour of a typed input") for c in blue]
    return out


def _formats(wb, vals, sheets):
    """FORMAT findings: a computed figure that shows as it was worked out, where most of the file's figures have a format."""
    got = []
    for name in sheets if vals is not None else []:
        for c in wb[name]._cells.values():
            v = vals[name][c.coordinate].value if _is_formula(c) and name in vals.sheetnames else None
            if isinstance(v, float) and abs(v - round(v, 2)) > 1e-9:
                got.append((c, v))
    bare = [(c, v) for c, v in got if c.number_format == "General"]
    return bare if len(bare) <= (1 - MOST) * len(got) else []


def audit(path, a, wb=None, vals=None):
    """How a workbook is built and how it looks: {category: [line]}. `a`: sheets, input_color, link_color."""
    from engines.forge.plain_budget import is_check, literals
    findings = defaultdict(list)
    wb = wb or load_workbook(path)
    sheets = [s for s in a.sheets.split(",") if s in wb.sheetnames] if a.sheets else [ws.title for ws in wb.worksheets]
    findings["PLUG"].extend(_plug_rows(wb, vals, sheets))
    if path:                                 # looks() leaves these out: audit.py names what was not worked out here from the figures themselves
        findings["UNSUPPORTED"].extend(_not_here(wb, sheets))
    findings["COLOR"].extend(f"{c.parent.title}!{c.coordinate}: {what}" for c, what in _colors(wb, sheets, a))
    findings["FORMAT"].extend(f"{c.parent.title}!{c.coordinate}: General format on a computed number ({v:.4g})" for c, v in _formats(wb, vals, sheets))
    for name in sheets:
        ws = wb[name]
        for row in ws.iter_rows():
            formulas = [c for c in row if _is_formula(c)]
            for c in formulas:
                f = c.value
                lits = [f"{x:g}" for x in literals(f, tolerance=True, check=is_check(f) or "check" in name.lower()) if x not in ALLOWED_LITERALS]
                if lits:
                    findings["HARDCODE"].append(f"{name}!{c.coordinate}: number(s) {', '.join(lits[:4])} typed inside {f[:70]}")
                up = f.upper()
                for v in VOLATILE:
                    if v in up:
                        findings["VOLATILE"].append(f"{name}!{c.coordinate}: {v[:-1]}")
    return findings


SAID = (("HARDCODE", "numbers typed inside formulas, which nobody finds when they change"), ("COLOR", "colours unlike the rest of the file"), ("FORMAT", "figures without a number format, where most have one"),
        ("VOLATILE", "functions that are worked out again at every change, which makes a large file slow"))


def looks(wb, vals, input_color=None, link_color=None, sheets=None, most=5):
    """One line for each category of audit() that has something, for engines/sheets/audit.py."""
    got = audit(None, argparse.Namespace(sheets=sheets, input_color=input_color, link_color=link_color), wb, vals)
    out = []
    for kind, what in SAID:
        lines = got.get(kind) or []
        if lines:
            out.append(f"{what}: {'; '.join(lines[:most])}" + (f"; and {len(lines) - most} more" if len(lines) > most else ""))
    return out


_MASTER = re.compile(r"(?i)\b(?:master|overall|all)\s+(?:checks?|status|result)\b|\bchecks?\s+(?:pass|ok|status|summary)\b|^\s*overall\s*$")

_ALL_CHECKS = re.compile(r"(?i)\b(?:master|overall|all)\s+checks?\b")


def _master_flag(wb, vals, named=False):
    """(where, value, zero_passes) of the workbook's master check: a defined name such as master_check, else a row
    labelled master, overall or all checks on a Checks or Cover sheet, else a Checks sheet's last 0/1/TRUE/FALSE in
    column C. None when there is none. Other numbers in column C are not a flag: the DCF kit keeps its limits there
    (0.005, 1e-06), and a run that read 1e-06 as "a check fails" fudged audited figures for 20 minutes (0.0.36).
    named=True: only a defined name or a row that says master, overall or all checks. The last 0 in column C may be any figure,
    and so may an "Overall result": sales lost in 2027 were told as a check that fails (1 Jan 2027).
    zero_passes is True for a sum-of-differences master (SUM or ABS formula, or a label saying it should be 0)."""
    def zero_ok(ws_f, coord, label=""):
        f = ws_f[coord].value if ws_f is not None else None
        return bool(re.search(r"(?i)\b(?:sum|abs|sumproduct)\(", f) if isinstance(f, str) and f.startswith("=") else False) \
            or bool(re.search(r"(?i)\b(?:should|must)\s+be\s+(?:zero|0)\b|=\s*0\b|\b0\s+(?:when|if)\s+(?:ok|right|correct)|"
                              r"\bdifferences?\b", label))
    try:
        names = dict(wb.defined_names.items())
    except Exception:                                       # noqa: BLE001 - an odd name table: fall back to rows
        names = {}
    for key in ("master_check", "checks_ok", "all_checks", "checks_pass", "overall_check"):
        dn = next((v for k, v in names.items() if k.lower() == key), None)
        if dn is None:
            continue
        for sheet, ref in dn.destinations:
            if sheet in vals.sheetnames:
                coord = ref.replace("$", "").split(":")[0]
                ws_f = wb[sheet] if sheet in wb.sheetnames else None
                return (f"{sheet}!{coord}", vals[sheet][coord].value, zero_ok(ws_f, coord))
    sheets = [ws for ws in vals.worksheets if re.search(r"(?i)check|cover|summary", ws.title)]
    for ws in sorted(sheets, key=lambda w: "check" not in w.title.lower()):
        ws_f = wb[ws.title] if ws.title in wb.sheetnames else None
        for row in ws.iter_rows():
            label = " ".join(str(c.value) for c in row[:3] if isinstance(c.value, str))
            if (_ALL_CHECKS if named else _MASTER).search(label):
                cell = next((c for c in row[1:] if isinstance(c.value, (bool, int, float))
                             or (isinstance(c.value, str) and _FLAGWORD.fullmatch(c.value.strip()))), None)
                if cell is not None:
                    return (f"{ws.title}!{cell.coordinate}", cell.value, zero_ok(ws_f, cell.coordinate, label))
    for ws in [] if named else vals.worksheets:
        if "check" not in ws.title.lower():
            continue
        last = None
        for row in ws.iter_rows(min_col=3, max_col=3):
            v = row[0].value
            if isinstance(v, bool) or (isinstance(v, (int, float)) and v in (0, 1)):
                last = row[0]
        if last is not None:
            return (f"{ws.title}!{last.coordinate}", last.value, False)
    return None


_FLAGWORD = re.compile(r"(?i)ok|pass(?:ed)?|true|fail(?:ed)?|false|error|✓|✗")


def _master_passes(value, zero_passes) -> bool | None:
    """True when the master check passes, False when it fails, None when it was not calculated."""
    if value is None:
        return None
    if isinstance(value, str):
        v = value.strip().lower()
        if v in ("ok", "pass", "passed", "true", "✓"):
            return True
        if v in ("fail", "failed", "false", "error", "✗"):
            return False
        return None
    if value is True:
        return True
    if value is False:
        return False
    if zero_passes:
        return abs(value) < 1e-9
    return value == 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("xlsx"); ap.add_argument("--recalc", help="kept for older calls: the app recalculates by itself")
    ap.add_argument("--no-recalc", action="store_true"); ap.add_argument("--sheets", help="only what stands on these sheets"); ap.add_argument("--strict", action="store_true")
    ap.add_argument("--input-color", help="hex of the workbook's input font color when it isn't blue (from modelmap style)")
    ap.add_argument("--link-color", help="hex of the workbook's cross-sheet link color when it isn't green")
    a = ap.parse_args()
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import kitenv
    kitenv.need("openpyxl")
    kitenv.use_soffice()
    from engines.sheets import audit as report
    got = report.report(a.xlsx, a.input_color, a.link_color, recalc=not a.no_recalc)
    if a.sheets:
        got["findings"] = [f for f in got["findings"] if f["where"].rpartition("!")[0] in a.sheets.split(",")]
    print(report.words(got))
    if not got["opened"]:
        sys.exit(2)
    faults = sum(f["level"] == "fault" for f in got["findings"])
    if not faults:
        print("AUDIT CLEAN")
    sys.exit(1 if a.strict and faults else 0)


if __name__ == "__main__":
    main()
