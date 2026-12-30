#!/usr/bin/env python3
"""modelaudit: consistency audit for any Excel financial model (yours, a client's, or one you just built).

usage: modelaudit.py MODEL.xlsx [--recalc PATH_TO_recalc.py] [--no-recalc] [--sheets Model,Inputs] [--strict]

Checks, per sheet:
  ERRORS       formula errors after a LibreOffice recalculation (#REF!, #DIV/0!, #NAME? ...)
  BROKEN ROW   a formula that differs in shape from the rest of its row (the commonest silent error)
  HARDCODE     a typed number sitting in a row of formulas, or a number typed inside a formula (=B5*1.05)
  COLOR        typed numbers not in blue, formulas in blue, pure links to another sheet (=Inputs!B5) not in green
  FORMAT       formula cells left in General number format
  LINK         links to other workbooks
  VOLATILE     OFFSET, INDIRECT, NOW, TODAY, RAND (slow, hard to audit)
  UNSUPPORTED  a function newer than Excel 2007 that the LibreOffice in use doesn't calculate, by trying it: not calculated
               here, so its figure is not checked. That is no fault of the file, and it isn't counted as one
  CHECKS       a sheet named Checks whose overall flag is not 1
  PLUG         a row labelled plug, balancing figure, unclassified, other adjustment, rounding difference or tolerance
               holding a typed number other than zero, or a difference that forces a check to zero
Exit code 1 with --strict when anything above (except FORMAT, VOLATILE and UNSUPPORTED) is found.
"""
import argparse, atexit, json, os, re, shutil, subprocess, sys, tempfile
from collections import Counter, defaultdict
import kitenv
kitenv.need("openpyxl")
kitenv.use_soffice()

from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string

REF = re.compile(r"(\$?)([A-Z]{1,3})(\$?)(\d+)(?![\d(])")
SHEETREF = re.compile(r"(?:'[^']+'|[A-Za-z_][\w. ]*)!")
NUMLIT = re.compile(r"(?<![A-Za-z$_\d.])(\d+\.\d+|\d+)(?![\d.(])")
ALLOWED_LITERALS = {"0", "1", "2", "3", "4", "5", "12", "100", "365", "360", "1000", "0.5", "0.000001", "0.001",
                    "365.25", "1000000", "1000000.0", "1000000000"}   # days in a year, unit scales
VOLATILE = ("OFFSET(", "INDIRECT(", "NOW(", "TODAY(", "RAND(", "RANDBETWEEN(")
BLUE = {"FF0000FF", "000000FF", "0000FF"}
GREEN = {"FF008000", "00008000", "008000"}


def strip_strings(f):
    return re.sub(r'"[^"]*"', '""', f)


def shape(formula, row, col):
    """Formula with every relative reference turned into an offset from the cell (R1C1 style)."""
    f = strip_strings(formula)

    def rep(m):
        cabs, cl, rabs, rw = m.group(1), m.group(2), m.group(3), int(m.group(4))
        c = column_index_from_string(cl)
        cs = f"C{c}" if cabs else f"C[{c - col}]"
        rs = f"R{rw}" if rabs else f"R[{rw - row}]"
        return rs + cs
    return REF.sub(rep, f)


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


def _scratch(prefix):
    """A folder for copies of the user's workbook, gone when this script ends: before, each run left one behind."""
    d = tempfile.mkdtemp(prefix=prefix)
    atexit.register(shutil.rmtree, d, True)
    return d


def run_recalc(path, script):
    tmp = _scratch("ma-")
    p = os.path.join(tmp, os.path.basename(path))
    shutil.copy(path, p)
    out = subprocess.run([sys.executable, script, p, "120"], capture_output=True, text=True).stdout
    try:
        res = json.loads(out[out.index("{"):])
    except ValueError:
        res = {"error": out[-300:]}
    return p, res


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


def _not_here(wb, sheets):
    """UNSUPPORTED lines: the cells with a function that this computer's LibreOffice doesn't calculate, or couldn't be asked about. Which ones is
    tried on that LibreOffice (meshpool_harness/xl_functions.py), never read from a list: a list is wrong after the next update."""
    app = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".."))
    if app not in sys.path:
        sys.path.append(app)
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


def audit(path, a):
    findings = defaultdict(list)
    vals = None
    if not a.no_recalc:
        rp, res = run_recalc(path, a.recalc)
        if "error" in res:
            findings["ERRORS"].append(f"recalculation did not run: {res['error']}")
        else:
            for kind, info in (res.get("error_summary") or {}).items():
                locs = info.get("locations", []) if isinstance(info, dict) else info
                findings["ERRORS"].append(f"{kind}: {info.get('count', len(locs)) if isinstance(info, dict) else len(locs)} cell(s), e.g. {', '.join(locs[:8])}")
            vals = load_workbook(rp, data_only=True)
    wb = load_workbook(path)
    sheets = a.sheets.split(",") if a.sheets else wb.sheetnames
    findings["PLUG"].extend(_plug_rows(wb, vals, sheets))
    findings["UNSUPPORTED"].extend(_not_here(wb, sheets))
    for name in sheets:
        ws = wb[name]
        rows = defaultdict(list)
        for row in ws.iter_rows():
            for c in row:
                if c.value is None:
                    continue
                rows[c.row].append(c)
        for r, cells in rows.items():
            formulas = [c for c in cells if isinstance(c.value, str) and c.value.startswith("=")]
            consts = [c for c in cells if isinstance(c.value, (int, float)) and not isinstance(c.value, bool)]
            # broken row: compare formula shapes across the row's formula cells (needs 3+ to have a majority)
            if len(formulas) >= 3:
                shapes = {c.coordinate: shape(c.value, c.row, c.column) for c in formulas}
                common, n = Counter(shapes.values()).most_common(1)[0]
                if n >= 2 and n < len(formulas):
                    span = [c.column for c in formulas if shapes[c.coordinate] == common]
                    lo, hi = min(span), max(span)
                    example = next(c for c in formulas if shapes[c.coordinate] == common)
                    for c in formulas:
                        if shapes[c.coordinate] != common and lo <= c.column <= hi:
                            findings["BROKEN ROW"].append(f"{name}!{c.coordinate}: {c.value[:70]}  (rest of row is like {example.coordinate}: {example.value[:50]})")
                # typed number in the middle of a formula row
                lo, hi = min(c.column for c in formulas), max(c.column for c in formulas)
                for c in consts:
                    if lo < c.column < hi:
                        findings["HARDCODE"].append(f"{name}!{c.coordinate}: typed {c.value} inside a row of formulas")
            for c in formulas:
                f = c.value
                body = SHEETREF.sub("", strip_strings(f))
                body = REF.sub("", body)
                lits = [x for x in NUMLIT.findall(body[1:]) if x not in ALLOWED_LITERALS]
                if lits:
                    findings["HARDCODE"].append(f"{name}!{c.coordinate}: number(s) {', '.join(lits[:4])} typed inside {f[:70]}")
                if "[" in f and "]" in f.split("!")[0]:
                    findings["LINK"].append(f"{name}!{c.coordinate}: {f[:80]}")
                up = f.upper()
                for v in VOLATILE:
                    if v in up:
                        findings["VOLATILE"].append(f"{name}!{c.coordinate}: {v[:-1]}")
                col = color_of(c)
                pure_link = re.fullmatch(r"=-?(?:'[^']+'|[A-Za-z_][\w.]*)!\$?[A-Z]{1,3}\$?\d+", f.strip()) is not None
                if col in BLUE:
                    findings["COLOR"].append(f"{name}!{c.coordinate}: formula in blue (blue is for typed inputs)")
                elif pure_link and col not in GREEN and not _greenish(col) and not (c.fill and c.fill.fgColor and c.fill.fgColor.rgb not in (None, "00000000")):
                    findings["COLOR"].append(f"{name}!{c.coordinate}: pure link to another sheet not in green")
                if c.number_format == "General" and vals is not None:
                    v = vals[name][c.coordinate].value
                    if isinstance(v, float) and abs(v) not in (0.0, 1.0):
                        findings["FORMAT"].append(f"{name}!{c.coordinate}: General format on a computed number ({v:.4g})")
            for c in consts:
                col = color_of(c)
                if col not in BLUE and c.column > 1:
                    findings["COLOR"].append(f"{name}!{c.coordinate}: typed number {c.value} not in blue")
    if vals is not None:
        flag = _master_flag(wb, vals)
        if flag is not None and _master_passes(flag[1], flag[2]) is False:   # None: not calculated
            findings["CHECKS"].append(f"{flag[0]}: the master check is {flag[1]} (a check fails)")
    return findings


_MASTER = re.compile(r"(?i)\b(?:master|overall|all)\s+(?:checks?|status|result)\b|\bchecks?\s+(?:pass|ok|status|summary)\b|^\s*overall\s*$")


def _master_flag(wb, vals):
    """(where, value, zero_passes) of the workbook's master check: a defined name such as master_check, else a row
    labelled master, overall or all checks on a Checks or Cover sheet, else a Checks sheet's last 0/1/TRUE/FALSE in
    column C. None when there is none. Other numbers in column C are not a flag: the DCF kit keeps its limits there
    (0.005, 1e-06), and a run that read 1e-06 as "a check fails" fudged audited figures for 20 minutes (0.0.36).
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
            if _MASTER.search(label):
                cell = next((c for c in row[1:] if isinstance(c.value, (bool, int, float))
                             or (isinstance(c.value, str) and _FLAGWORD.fullmatch(c.value.strip()))), None)
                if cell is not None:
                    return (f"{ws.title}!{cell.coordinate}", cell.value, zero_ok(ws_f, cell.coordinate, label))
    for ws in vals.worksheets:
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
    ap.add_argument("xlsx"); ap.add_argument("--recalc", default=os.environ.get("XLSX_RECALC") or (
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "third_party", "xlsx", "recalc.py")
        if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "third_party", "xlsx", "recalc.py"))
        else "/mnt/skills/public/xlsx/scripts/recalc.py"))
    ap.add_argument("--no-recalc", action="store_true"); ap.add_argument("--sheets"); ap.add_argument("--strict", action="store_true")
    ap.add_argument("--max", type=int, default=15, help="lines shown per category")
    ap.add_argument("--input-color", help="hex of the workbook's input font color when it isn't blue (from modelmap style)")
    ap.add_argument("--link-color", help="hex of the workbook's cross-sheet link color when it isn't green")
    a = ap.parse_args()
    if a.input_color:
        BLUE.clear(); BLUE.update({a.input_color.upper(), "FF" + a.input_color.upper(), "00" + a.input_color.upper()})
    if a.link_color:
        GREEN.clear(); GREEN.update({a.link_color.upper(), "FF" + a.link_color.upper(), "00" + a.link_color.upper()})
    fnd = audit(a.xlsx, a)
    order = ["ERRORS", "CHECKS", "PLUG", "BROKEN ROW", "HARDCODE", "LINK", "UNSUPPORTED", "COLOR", "FORMAT", "VOLATILE"]
    for k in order:
        items = fnd.get(k, [])
        print(f"{k:<12} {len(items)}")
        for line in items[: a.max]:
            print(f"   {line}")
        if len(items) > a.max:
            print(f"   ... {len(items) - a.max} more")
    serious = sum(len(fnd.get(k, [])) for k in order if k not in ("FORMAT", "VOLATILE", "UNSUPPORTED"))
    print("AUDIT CLEAN" if serious == 0 else f"AUDIT FOUND {serious} issue(s) to fix")
    sys.exit(1 if a.strict and serious else 0)


if __name__ == "__main__":
    main()
