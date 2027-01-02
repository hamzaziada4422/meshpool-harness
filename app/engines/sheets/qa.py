"""Workbook QA: LibreOffice recalculation, error scan, circular refs, hardcoded numbers, structure."""
from __future__ import annotations

import re
import subprocess
import tempfile
import time
from contextvars import ContextVar
from pathlib import Path

from openpyxl import load_workbook

from meshpool_harness.core.swallowed import swallowed
from meshpool_harness.xl_cells import is_error as _is_error, meant_na as _meant_na
from engines.sheets.graph import assumed as _assumed, ties as _ties
from engines.sheets.words import money_unit as _money_unit, names_source as _names_source, period as _period, unit as _unit

ERRORS = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!", "Err:", "#ERR", "#SPILL!", "#CALC!", "#GETTING_DATA")
CALC_SHEETS = re.compile(r"calc|model|output|summary|dashboard|p&l|pnl|forecast|valuation", re.I)
INPUT_SHEETS = re.compile(r"input|assumption|data|source|raw", re.I)
FINANCE_SHEETS = re.compile(r"comps|precedent|dcf|valuation", re.I)
RECALC_TIMEOUT_S = 180
UNTIL: ContextVar = ContextVar("recalc_until", default=None)      # time.monotonic() at which nobody waits for a recalculation any more


def recalc(xlsx_path: str, out_dir: str, timeout: float | None = None) -> str:
    """Round-trip through LibreOffice headless so every formula gets a computed cached value. The copy goes to out_dir,
    which the caller owns (recalc_values reads it and removes it at once), so a long-running app keeps no scratch
    folder per call.

    Every attempt (the kept LibreOffice, then the one-off run, then one more one-off run with a fresh profile when
    LibreOffice exits without writing the file, as it does when it is killed mid-save under load) shares ONE deadline,
    `timeout` (RECALC_TIMEOUT_S by default): the attempts used to have 180 s each. Out of time: TimeoutExpired."""
    from engines.forge.common import convert_cached, convert_keep
    from meshpool_harness.office_runtime import Unavailable, find_soffice
    soffice = find_soffice()
    if not soffice:
        raise Unavailable()                          # says why: not installed, or a system copy Meshpool does not use
    total = float(timeout if timeout is not None else RECALC_TIMEOUT_S)
    if (until := UNTIL.get()) is not None:
        total = min(total, max(5.0, until - time.monotonic()))
    ends = time.monotonic() + total
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    dest = out / (Path(xlsx_path).stem + ".xlsx")             # converted to .xlsx, whatever it came in as (.xlsm)
    # the finish gate, the review digest and validate_xlsx recalculate the same unchanged file: the same bytes are not
    # run again (one key for every caller)
    key = recalc_key(xlsx_path, soffice)
    if convert_cached(key, dest):
        return str(dest)
    from meshpool_harness import lo_session                  # the kept LibreOffice: no new process per workbook
    made = lo_session.convert(soffice, xlsx_path, "xlsx:Calc MS Excel 2007 XML", str(out), total, recalc=True)
    if made is not None and made.exists():
        convert_keep(key, made)
        return str(made)
    from meshpool_harness.lo_run import RunFailed, run_soffice
    from meshpool_harness.xl_values import _recalc_profile
    r = None
    for attempt in range(2):
        left = ends - time.monotonic()
        if left < 5:
            raise subprocess.TimeoutExpired([soffice, "--convert-to", "xlsx"], total)
        t0 = time.time()
        with tempfile.TemporaryDirectory(prefix="meshpool-lo-qa-") as profile:           # a fresh profile each attempt
            _recalc_profile(Path(profile))   # recalculate on load: else LibreOffice keeps the workbook's cached values
            # its own process group, killed whole on a timeout (soffice.bin outlives a plain kill of soffice), in the
            # clean environment, a slow first start tried once more
            r = run_soffice([soffice, f"-env:UserInstallation={Path(profile).as_uri()}", "--headless", "--calc",
                             "--norestore", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", str(out),
                             xlsx_path], left)
        if r.returncode:
            raise RunFailed(r, soffice)
        if dest.exists() and dest.stat().st_mtime >= t0 - 2:     # this run wrote it
            convert_keep(key, dest)
            return str(dest)
        if dest.exists() and attempt:
            return str(dest)
        # exit code 0 is not "the file is there": killed mid-save ("SfxBaseModel::impl_store ... failed") it exits 0
        # having written nothing. Once more with a fresh profile, within the same deadline.
    import subprocess as _sp
    miss = _sp.CompletedProcess(r.args, 1, r.stdout, (r.stderr or "") + "\nsource file could not be loaded"
                                if not (r.stderr or "").strip() else r.stderr)
    e = RunFailed(miss, soffice)
    e.reason = "LibreOffice exited without writing the recalculated workbook (" + \
        ((r.stderr or r.stdout or "").strip()[:200] or "no output") + ")"
    raise e


def recalc_key(xlsx_path: str, soffice: str) -> str:
    """The one cache key for a recalculated copy of this file (qa.recalc, validate_xlsx, the finish gate)."""
    from engines.forge.common import convert_key
    return convert_key(xlsx_path, "xlsx:Calc MS Excel 2007 XML", soffice, "calc")


def recalc_values(xlsx_path: str):
    """The workbook with values (data_only) after a LibreOffice recalculation. The recalculated copy is read whole and
    its scratch folder removed before this returns."""
    with tempfile.TemporaryDirectory(prefix="recalc_") as out:
        return load_workbook(recalc(xlsx_path, out), data_only=True)


def values_or_why(xlsx_path: str):
    """(the recalculated workbook with values, "") or (None, why) when there is no LibreOffice to run (why carries
    how to install it) or LibreOffice could not recalculate this workbook. For the callers that show or compare
    values: they say the values were not checked, with this reason, never a silent pass. Other errors (an unreadable
    file) are raised."""
    from meshpool_harness import office_runtime
    from meshpool_harness.lo_run import RunFailed
    try:
        return recalc_values(xlsx_path), ""
    except RunFailed as e:
        return None, f"LibreOffice could not recalculate the workbook: {e}"
    except subprocess.TimeoutExpired:
        return None, "LibreOffice could not recalculate the workbook: it did not finish in time"
    except RuntimeError as e:
        if not office_runtime.is_unavailable(e):
            raise
        return None, str(e) or office_runtime.unavailable_reason()


MAX_SCAN_ROWS = 20000
PLACEHOLDER = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}")
# Checks, Check, Error checks (not Checklist). Not "Market check": it sets the model against prices the user types on
# that tab, so reading its own input cells is the design (a live DCF was sent back 4 times for 16 such "failures")
CHECK_SHEETS = re.compile(r"(?<!market )\bchecks?\b|\bcontr[oôóò]l(?:es?|os|l[io])\b|\bv[eé]rifications?\b|\bkontroll(?:e|en)\b|"
                          r"\bpr[uü]fung(?:en)?\b|\bverificaciones\b|(?:ال)?(?:تحقق|فحوصات|اختبارات)", re.I)     # a French "Contrôles" was not seen
FAILING = ("ERROR", "FAIL", "FAILED", "NOT OK", "MISMATCH", "DOES NOT TIE")
_CELLREF = re.compile(r"^(\$?[A-Za-z]{1,3}\$?\d+(:\$?[A-Za-z]{1,3}\$?\d+)?|\$?[A-Za-z]{1,3}:\$?[A-Za-z]{1,3}|"
                      r"\$?\d+:\$?\d+)$")
_MAX_REF_CELLS = 20000


def formula_refs(formula: str) -> list[tuple[str | None, str]]:
    """(sheet or None, reference) for every reference in a formula; a defined name comes back as (None, name)."""
    from openpyxl.formula.tokenizer import Token, Tokenizer
    out = []
    for t in Tokenizer(formula).items:
        if t.type == Token.OPERAND and t.subtype == Token.RANGE:
            if "!" in t.value:
                sh, _, ref = t.value.rpartition("!")
                if len(sh) >= 2 and sh[0] == sh[-1] == "'":
                    sh = sh[1:-1].replace("''", "'")
                out.append((sh, ref))
            else:
                out.append((None, t.value))
    return out


def _ref_cells(ws, ref: str):
    """The cells a reference covers, without creating any (openpyxl creates a cell on access); None when the extent
    cannot be judged (whole columns or rows, a huge range, a malformed reference)."""
    from openpyxl.utils.cell import range_boundaries
    try:
        c0, r0, c1, r1 = range_boundaries(ref.replace("$", ""))
    except (ValueError, TypeError):
        return None
    store = getattr(ws, "_cells", None)                      # a chartsheet has none
    if store is None or None in (c0, r0, c1, r1) or (c1 - c0 + 1) * (r1 - r0 + 1) > _MAX_REF_CELLS:
        return None
    return [store.get((r, c)) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)]


def _blank(cell) -> bool:
    return cell is None or cell.value is None or (isinstance(cell.value, str) and not cell.value.strip())


def hollow_checks(wb) -> list[dict]:
    """Check formulas that cannot be checking anything, on every Checks tab of a formula workbook (data_only=False):
    - every cell they reference is empty (=B12-SUM(B10:G10) written on the Checks tab reads its own blank cells and
      always shows OK);
    - every cell they reference is a typed value on the Checks tab itself, so they never look at the figures they are
      meant to check.
    References through defined names are followed. A formula with a reference that cannot be judged (a whole column,
    a name bound to a constant, an unknown sheet) is left alone. Returns [{"cell", "formula", "kind", "detail"}]."""
    names: dict[str, list] = {}
    try:
        items = list(wb.defined_names.items())
    except AttributeError:
        items = [(d.name, d) for d in wb.defined_names.definedName]
    for n, dn in items:
        try:
            names[n.lower()] = list(dn.destinations)
        except Exception:  # noqa: BLE001 - a name bound to a constant or an expression
            names[n.lower()] = []
    out = []
    for ws in wb.worksheets:
        if not CHECK_SHEETS.search(ws.title):
            continue
        local = {}
        try:
            for n, dn in ws.defined_names.items():
                local[n.lower()] = list(dn.destinations)
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "engines.sheets.qa.hollow_checks")
        for row in ws.iter_rows(max_row=min(ws.max_row, MAX_SCAN_ROWS)):
            for c in row:
                v = c.value
                if not (isinstance(v, str) and v.startswith("=")):
                    continue
                try:
                    refs = formula_refs(v)
                except Exception:  # noqa: BLE001 - a formula the tokenizer cannot read: not judged here
                    continue
                cells, judged = [], bool(refs)
                for sh, ref in refs:
                    if sh is None and not _CELLREF.match(ref):
                        targets = local.get(ref.lower()) or names.get(ref.lower())
                        if not targets:
                            judged = False
                            break
                    else:
                        targets = [(sh or ws.title, ref)]
                    for tsh, tref in targets:
                        got = _ref_cells(wb[tsh], tref) if tsh in wb.sheetnames else None
                        if got is None:
                            judged = False
                            break
                        cells += [(tsh, x) for x in got]
                    if not judged:
                        break
                if not judged or not cells:
                    continue
                where = f"{ws.title}!{c.coordinate}"
                if all(_blank(x) for _, x in cells):
                    out.append({"cell": where, "formula": v, "kind": "check_refs_empty", "detail": (
                        f"{v[:80]} points only at empty cells, so it reads 0 and the check shows OK without checking "
                        "anything. Reference the tab that holds the figures, e.g. ='Budget'!B12-SUM('Budget'!B10:G10) "
                        "(B.add_check(..., sheet='Budget') does this)")})
                elif all(tsh == ws.title for tsh, _ in cells) and not any(
                        isinstance(x.value, str) and x.value.startswith("=") for _, x in cells if x is not None):
                    out.append({"cell": where, "formula": v, "kind": "check_refs_own_sheet", "detail": (
                        f"{v[:80]} only reads typed values on the {ws.title} tab itself, not the figures it is meant "
                        "to check. Reference the tab that holds them, e.g. ='Budget'!B12-SUM('Budget'!B10:G10)")})
    return out


JUDGEMENT_HEAD = re.compile(r"(?i)\bjudgement flags?\b|\bnot in the master check\b|\bjudgement[s]? to explain\b")


def judgement_rows(ws) -> set[int]:
    """Rows of a checks sheet under a "Judgement flags (not in the master check: explain each FALSE one)" heading: a
    FALSE there is a judgement the Cover explains (a WACC above a mature-market band), not a check that fails to tie.
    The checker reported such a flag as "does not tie" and its master check as wrong (0.0.36 Edita DCF)."""
    start = None
    for row in ws.iter_rows(max_row=min(ws.max_row or 0, 400), max_col=3):
        for c in row:
            if isinstance(c.value, str) and JUDGEMENT_HEAD.search(c.value):
                start = c.row
                break
        if start:
            break
    return set(range(start + 1, (ws.max_row or start) + 1)) if start else set()


def _row_label(ws, c) -> str:
    """The plain-words label of a check cell: the nearest text to its left that is not a status word."""
    for col in range(c.column - 1, 0, -1):
        lab = ws.cell(row=c.row, column=col).value
        if isinstance(lab, str) and lab.strip() and not lab.startswith("=") and lab.strip().upper() not in FAILING \
                and lab.strip().upper() != "OK":
            return lab.strip()
    return c.coordinate


def _failing(value) -> bool:
    return value is False or (isinstance(value, str) and value.strip().upper() in FAILING)


def _without_meant(issues: list, wb) -> list:
    """The issues without the #N/A that somebody typed where there is no figure yet (xl_cells.meant_na)."""
    from engines.forge.validate_xlsx import _refs
    bad, typed = {}, set()
    for i in issues:
        if i["check"] in ("error_literal", "formula_error"):
            sh, _, at = i["cell"].rpartition("!")
            v = str(wb[sh][at].value).strip()
            bad[sh, at] = _refs(v, sh, {}, set(wb.sheetnames)) if v.startswith("=") else ()
            if v == "#N/A":
                typed.add((sh, at))
    meant = {f"{sh}!{at}" for sh, at in _meant_na(bad, typed)}
    return [i for i in issues if i["check"] != "error_literal" or i["cell"] not in meant]


def check(xlsx_path: str, expect_sheets: list[str] | None = None, allow_hardcoded: bool = False,
          truth: bool = True) -> dict:
    """Returns {"issues": [...], "warnings": [...], "stats": {...}}. issues empty == pass.
    allow_hardcoded only relaxes the blunt "typed number on a calculation sheet" rule (for sheets that carry data);
    the workbook-truth rules (engines/sheets/truth.py: recomputation, balance-sheet plugs, check formulas that cannot
    fail, typed figures in calculated rows) always run on a model, since no setting makes those acceptable.
    truth=False leaves them out (lists and tables)."""
    warnings = []
    issues = []
    wb_f = load_workbook(xlsx_path, data_only=False)
    try:
        wb_v = recalc_values(xlsx_path)
    except RuntimeError as e:
        from meshpool_harness.office_runtime import is_unavailable
        if not is_unavailable(e):
            raise
        wb_v = None                                  # no LibreOffice: structure checks only
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError, OSError) as e:
        wb_v = None                                  # recalculation failed: structure checks, and say so
        why = (getattr(e, "reason", "") or
               (f"LibreOffice took longer than {int(e.timeout)} seconds" if isinstance(e, subprocess.TimeoutExpired)
                else f"LibreOffice could not start: {e}" if isinstance(e, OSError) else type(e).__name__))
        issues.append({"check": "recalc_failed", "cell": "",
                       "detail": f"Could not recalculate the workbook to check its values ({why}); "
                                 "formulas and structure were checked, values were not."})
    n_formula = n_numeric_const = n_ph = 0
    for si, ws in enumerate(wb_f.worksheets):
        wv = None
        if wb_v is not None:                          # LibreOffice truncates long sheet names: fall back to position
            wv = wb_v[ws.title] if ws.title in wb_v.sheetnames else wb_v.worksheets[si]
        is_calc = bool(CALC_SHEETS.search(ws.title)) and not INPUT_SHEETS.search(ws.title)
        is_checks = bool(CHECK_SHEETS.search(ws.title))
        judged = judgement_rows(ws) if is_checks else set()
        for row in ws.iter_rows(max_row=min(ws.max_row, MAX_SCAN_ROWS)):   # huge data tabs are sampled
            typed = []
            for c in row:
                v = c.value
                if v is None:
                    continue
                cv = wv[c.coordinate].value if wv is not None else None
                if isinstance(v, str) and v.startswith("="):
                    n_formula += 1
                    ph = PLACEHOLDER.findall(v)
                    if ph:                    # a Python template written without formatting: Excel sees {ocf_row}
                        n_ph += 1
                        if n_ph <= 5:
                            issues.append({"check": "unformatted_placeholder", "cell": f"{ws.title}!{c.coordinate}",
                                           "detail": f"{v[:60]} holds the literal {ph[0]}: the formula was written "
                                                     "from a plain string, not an f-string, so Excel shows #N/A. "
                                                     "Write it with f'...' so the row number goes in."})
                        continue
                    if cv is None and wv is not None and '""' not in v:   # ="" results read back as None
                        issues.append({"check": "formula_no_value", "cell": f"{ws.title}!{c.coordinate}",
                                       "detail": v[:80]})
                    if isinstance(cv, str) and cv.startswith(ERRORS):
                        kind = "circular_ref" if "522" in cv or "523" in cv else "formula_error"
                        issues.append({"check": kind, "cell": f"{ws.title}!{c.coordinate}", "detail": f"{cv} <- {v[:80]}"})
                    elif is_checks and _failing(cv) and c.row not in judged:   # the recalculated copy, never the cache
                        if not _ties(wb_f, v, ws.title):              # a covenant or a target that is missed: a result, not a slip
                            issues.append({"check": "limit_missed", "cell": f"{ws.title}!{c.coordinate}", "detail": f"'{_row_label(ws, c)}' shows {cv} ({v[:80]})"})
                            continue
                        issues.append({"check": "check_not_tying", "cell": f"{ws.title}!{c.coordinate}",
                                       "detail": f"'{_row_label(ws, c)}' shows {cv} after recalculation: the figures "
                                                 f"it compares do not tie ({v[:80]})"})
                elif isinstance(v, str) and _is_error(v.strip()):
                    issues.append({"check": "error_literal", "cell": f"{ws.title}!{c.coordinate}", "detail": v})
                elif isinstance(v, (int, float)) and not isinstance(v, bool):
                    n_numeric_const += 1
                    # numbers typed into calculation/output sheets are the classic hardcode failure
                    # a section heading's fill marks a label; bold does not (a typed figure in bold is still typed),
                    # and a blue input on a calculation sheet is an input by the colour convention
                    is_label = c.fill is not None and c.fill.fgColor is not None \
                        and str(c.fill.fgColor.rgb).endswith("1B2333")
                    if is_calc and not allow_hardcoded and c.column > 1 and not is_label and not _blue(c) \
                            and (ws.title, c.row, c.column) not in _assumed(wb_f):
                        typed.append(c)
            if typed:                                             # a row of them is one finding
                more = f", and {len(typed) - 1} more in this row" if len(typed) > 1 else ""
                issues.append({"check": "hardcoded_number", "cell": f"{ws.title}!{typed[0].coordinate}",
                               "detail": f"{typed[0].value} typed into a calculation sheet{more}; reference Inputs instead"})
    issues += [{"check": h["kind"], "cell": h["cell"], "detail": h["detail"]} for h in hollow_checks(wb_f)]
    if truth:
        try:
            from engines.sheets import truth as _truth
            for f in _truth.findings(wb_f, wb_v, xlsx_path)["findings"]:
                row = {"check": f["check"], "cell": f["cell"], "detail": f["detail"], "rule": f["rule"]}
                (issues if f["severity"] == "error" else warnings).append(row)
        except Exception as e:  # noqa: BLE001 - the extra rules never stop the existing ones
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "sheets.qa.truth")
    if n_ph > 5:
        issues.append({"check": "unformatted_placeholder", "cell": "", "detail": f"{n_ph} formulas in all hold "
                       "{name} placeholders; fix the code that writes them (use f-strings), then save again"})
    names = list(wb_f.defined_names.keys()) if hasattr(wb_f.defined_names, "keys") else [d.name for d in wb_f.defined_names.definedName]
    if expect_sheets:
        missing = [s for s in expect_sheets if s not in wb_f.sheetnames]
        if missing:
            issues.append({"check": "missing_sheets", "cell": "", "detail": missing})
    if n_formula == 0:
        issues.append({"check": "no_formulas", "cell": "", "detail": "workbook has no live formulas"})
    checks_status = None
    if wb_v is not None and "Checks" in wb_f.sheetnames:
        try:                                         # the master check cell, read from the recalculated values
            checks_status = read_ref(wb_v, "Checks!F3")
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "engines.sheets.qa.check")
    if any(i["check"] == "error_literal" and i["detail"].strip() == "#N/A" for i in issues):
        issues = _without_meant(issues, wb_f)
    return {"issues": issues, "warnings": warnings, "stats": {"sheets": wb_f.sheetnames, "formulas": n_formula,
                                        "numeric_constants": n_numeric_const, "named_ranges": names,
                                        "checks_status": checks_status, "recalculated": wb_v is not None}}


def value(xlsx_path: str, ref: str):
    """Computed value of 'Sheet!A1' or a named range after LibreOffice recalc (for gold-answer checks)."""
    try:
        wb = recalc_values(xlsx_path)
    except RuntimeError as e:
        from meshpool_harness.office_runtime import is_unavailable
        if is_unavailable(e):
            return None                              # no LibreOffice: value unknown, not a failure
        raise
    return read_ref(wb, ref)


def read_ref(wb, ref: str):
    """Value of 'Sheet!A1' or a defined name in an already-loaded (recalculated) workbook."""
    if "!" in ref:
        sh, cell = ref.split("!", 1)
        return wb[sh.strip("'")][cell.replace("$", "")].value
    dn = wb.defined_names[ref]
    (sh, cell), = list(dn.destinations)
    return wb[sh][cell.replace("$", "")].value


def _blue(c) -> bool:
    col = c.font.color if c.font is not None else None
    return bool(col is not None and col.type == "rgb" and str(col.rgb).upper().endswith("0000FF"))


def _last_value_col(ws, r: int) -> int:
    """The last column of row r that holds a number: the note of a row of twelve monthly inputs sits after it (0.0.36
    stress, budget: "Inputs | 1 | 0.98 | ... | 1.12 | Seasonality from the owner's 2026 till data" was not read)."""
    last = 0
    for c in ws[r]:
        if isinstance(c.value, (int, float)) and not isinstance(c.value, bool):
            last = c.column
    return last


def _row_note(ws, r: int, col: int) -> bool:
    """A source written beside a typed figure, in a table with no Source header: words that are no unit in
    one of the four cells to its right (Hermes, 0.0.36 gate: Inputs rows of label, value, blank, source, under a line
    that says "Column D gives the source or the reason")."""
    for k in range(col + 1, col + 5):
        v = ws.cell(row=r, column=k).value
        if isinstance(v, str) and not v.startswith("=") and (len(v.strip()) >= 12 or len(v.strip()) >= 3 and not (_unit(v) or _money_unit(v) or _period(v))):
            return True
    return False


def _source_line(ws, r: int) -> bool:
    """A line right under the block of row r, or in it, that begins by naming its source: 'Source: annual reports for 2026'."""
    for k in range(r + 1, min(ws.max_row, r + 60) + 1):
        row = [c.value for c in ws[k][:6] if c.value not in (None, "")]
        first = row[0] if row and isinstance(row[0], str) else ""
        if first and len(row) == 1 and _names_source(first):
            return True
        if not row:                                               # one empty line may stand between a block and its source
            after = [c.value for c in ws[k + 1][:6] if c.value not in (None, "")] if k < ws.max_row else []
            return len(after) == 1 and isinstance(after[0], str) and _names_source(after[0])
    return False


_YEAR_TAIL = re.compile(r"[,;:\s-]*\(?(?:FY|CY)?\s?'?\d{2,4}[AEFB]?\)?\s*$", re.I)


_ORDINAL = re.compile(r"^(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)\s+", re.I)


def _stem(label) -> str:
    """The series a row belongs to: its label less a trailing year ("Services growth, FY2029"), a leading ordinal
    ("Third period offset") or what follows the first comma ("Bull case, terminal growth movement"); "" for a row
    that is not one of a series."""
    t = str(label or "").strip()
    out = _ORDINAL.sub("", _YEAR_TAIL.sub("", t)).strip()
    if out == t and "," in t:
        out = t.split(",", 1)[0].strip()
    return out.lower() if out and out != t else ""


def _series_note(ws, r: int, col: int) -> bool:
    """A year of a forecast series ("Services growth, FY2029") under the series' first year, which carries the note
    ("Services growth, FY2027 | 12% | | Services grew 14% in FY2026 ...", then FY2028 to FY2031 with none)."""
    stem = _stem(ws.cell(row=r, column=1).value)
    if not stem:
        return False                                       # not part of a series
    k = r - 1
    while k >= 1:
        if _stem(ws.cell(row=k, column=1).value) != stem:
            return False
        if _row_note(ws, k, col):
            return True
        k -= 1
    return False


def _said_on_top(ws) -> bool:
    """The line under the tab's title says where its typed figures come from, once for all of them, as analysts do:
    "Blue: typed in from your files. Policy 5.2, bank quote of 1 December 2026"."""
    for row in ws.iter_rows(min_row=1, max_row=4, values_only=True):
        said = [v for v in row if v not in (None, "")]
        if len(said) == 1 and isinstance(said[0], str) and len(said[0]) >= 30 and re.search(
                r"\b(from|source|blue|per|quote[ds]?|taken|forecast of|policy)\b", said[0], re.I) \
                and re.search(r"\d|\bfiles?\b", said[0]) and not re.search(r"\bcolumn\b", said[0], re.I):      # "Column D gives the source" names none
            return True
    return False


def unsourced(wb, any_colour: bool = False, inputs=INPUT_SHEETS, black: bool = False) -> list[dict]:
    """The rows of typed inputs that say nowhere where they come from: [{"sheet", "row", "cols", "label", "column": the table has a Source column,
    "inputs": it stands on a sheet of inputs, "said": the words of missing_sources, "" for a row that another one speaks for}].
    any_colour: under a Source column a typed figure counts whatever its colour; black: on a sheet of inputs too, though it has no such column. `inputs`: what a sheet of inputs is called."""
    heads = _assumed(wb, heads=True)                             # a year or the axis of a table has no source
    out = []
    for ws in wb.worksheets:
        if re.search(r"check|cover", ws.title, re.I):
            continue
        is_inputs = bool(inputs.search(ws.title))
        told = _said_on_top(ws)
        headers: dict[int, int | None] = {}                 # header row -> Source column (None: table has none)
        for row in ws.iter_rows():
            for c in row:
                dark = c.fill is not None and c.fill.fgColor is not None and str(c.fill.fgColor.rgb).endswith("1B2333")
                # "Source", or a short header that names it ("Basis, source or note"; 0.0.36 stress: not read)
                src = isinstance(c.value, str) and len(c.value.strip()) <= 40 and not c.value.startswith("=") and _names_source(c.value) and ":" not in c.value
                if dark or src:                         # the house header fill, or any header cell that says Source
                    headers.setdefault(c.row, None)
                    if src:
                        headers[c.row] = c.column
        done: dict[int, dict | None] = {}                   # row -> its entry, or None when its source is known
        loose: dict[int, dict] = {}
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                if not (isinstance(v, (int, float)) and not isinstance(v, bool)) or not v or (ws.title, c.row, c.column) in heads:
                    continue
                blue = _blue(c)
                if not blue and not any_colour:
                    continue
                above = [h for h in headers if h < c.row]
                sc = headers[max(above)] if above else None
                if not blue and not (black and is_inputs) and (sc is None or c.column > sc):
                    continue
                if c.row in done or c.row in loose:
                    if entry := done.get(c.row) or loose.get(c.row):
                        entry["cols"].append(c.column)
                    continue
                if _source_line(ws, c.row):
                    done[c.row] = None
                    continue
                label = ws.cell(row=c.row, column=1).value or ""
                if sc is None and (_row_note(ws, c.row, c.column) or _series_note(ws, c.row, c.column)
                                   or _row_note(ws, c.row, _last_value_col(ws, c.row))):
                    done[c.row] = None                        # no Source header: the note beside the figure says it
                    continue                                  # ("Share price | 338.65 | | Nasdaq close, 11 Dec 2026")
                if sc is None and told:
                    done[c.row] = None
                    continue
                entry = {"sheet": ws.title, "row": c.row, "cols": [c.column], "label": str(label), "column": sc is not None, "inputs": is_inputs, "said": ""}
                if sc is None:
                    if is_inputs:
                        out.append({**entry, "said": f"{ws.title} row {c.row} ({label}): no Source column beside it"})
                        done[c.row] = out[-1]
                    else:                                     # any other tab: typed inputs still need to say where from
                        loose[c.row] = entry
                    continue
                s = ws.cell(row=c.row, column=sc).value
                figure = isinstance(s, (int, float)) and not isinstance(s, bool)
                if (s is None or figure) and _row_note(ws, c.row, _last_value_col(ws, c.row)):
                    done[c.row] = None                        # a row of monthly figures runs through the Source column
                    continue                                  # and carries its note after the last month
                if s is None or not str(s).strip() or figure:
                    out.append({**entry, "said": f"{ws.title}!{ws.cell(row=c.row, column=sc).coordinate} ({label})"})
                    done[c.row] = out[-1]
                else:
                    done[c.row] = None
        rows = sorted(loose)
        if len(rows) >= 2:                                # a generic workbook (budget, LBO, comps): one line per tab
            loose[rows[0]]["said"] = (f"{ws.title} rows {rows[0]}-{rows[-1]}: {len(rows)} typed inputs and no Source column: add one "
                                      "(where each figure comes from) or write the figures as formulas")
        out += [loose[r] for r in rows]
    return out


def missing_sources(xlsx_path: str) -> list[str]:
    """Valuation workbooks (a Comps, Precedents, DCF or Valuation tab): every typed input (blue number) must carry a
    Source in its table's Source column (the assumption book on Inputs; the peer/deal rows on Comps/Precedents).
    Returns one entry per input row without a source, e.g. "Inputs!C7 (Risk-free rate (%))"; the inputs of a tab
    that has no Source column at all are one entry. sheets/expert.py makes the question for the person of it."""
    return [x["said"] for x in unsourced(load_workbook(xlsx_path)) if x["said"]]


METHOD_FAMILIES = {   # valuation method -> names or sheet titles that show the workbook used it
    "DCF": (r"^(\w+_)?dcf_per_share$", r"^dcf"),
    "trading comps": (r"^comps_", r"^comps|trading comp"),
    "precedent transactions": (r"^prec_", r"^precedent"),
    "sum of the parts": (r"^sotp_", r"^sotp|sum of the parts"),
    "NAV": (r"^nav_", r"^nav\b|net asset"),
    "dividend discount": (r"^ddm_", r"^ddm|dividend discount"),
    "excess return": (r"^(er|excess_return)_", r"^excess return|residual income"),
    "LBO": (r"^lbo_", r"^lbo"),
}


def _labels(ws, col: int = 1) -> list[str]:
    return [str(c.value).strip() for c in ws.iter_cols(min_col=col, max_col=col).__next__() if c.value is not None]


def model_gaps(xlsx_path: str) -> list[str]:
    """Integrated-model and valuation rules the engine enforces before a finance workbook is accepted:
    - a DCF takes its cash flows from integrated statements (a balance sheet in the workbook);
    - integrated statements carry a balance-sheet-balances check and a cash-tie check on the Checks tab;
    - a DCF or integrated model has base / bull / bear cases behind one switch (names scenario, *_bull, *_bear);
    - more than one valuation method needs the weighting table: weights that sum to 100% (a check), a weighted
      value per share, and a justification on every weighted method.
    Returns one message per gap."""
    wb = load_workbook(xlsx_path)
    names = {k.lower() for k in wb.defined_names.keys()}
    titles = [s.lower() for s in wb.sheetnames]
    out = []
    has_bs = any(lab.lower() == "total liabilities and equity" for ws in wb.worksheets for lab in _labels(ws))
    used = [fam for fam, (nre, tre) in METHOD_FAMILIES.items()
            if any(re.search(nre, n) for n in names) or any(re.search(tre, t) for t in titles)]
    dcf = "DCF" in used
    checks = [lab.lower() for lab in _labels(wb["Checks"])] if "Checks" in wb.sheetnames else []
    if dcf and not has_bs:
        out.append("DCF without integrated statements: build the income statement, balance sheet and cash flow with "
                   "B.three_statement (drivers, working-capital days, PP&E roll-forward, debt, equity) and take free "
                   "cash flow from them with B.dcf_from_statements")
    if has_bs:
        if not any("balance sheet balances" in c for c in checks):
            out.append("No balance-sheet-balances check on the Checks tab (total assets minus total liabilities and "
                       "equity, every year)")
        if not any(re.search(r"cash (ties|equals|flow closing cash)|closing cash equals", c) for c in checks):
            out.append("No cash-tie check on the Checks tab (cash flow closing cash equals balance sheet cash)")
    if (dcf or has_bs) and not ("scenario" in names and any(n.endswith("_bull") for n in names)
                                and any(n.endswith("_bear") for n in names)):
        out.append("No scenarios: put the drivers in B.scenario_book (base / bull / bear with one switch named "
                   "scenario) and show all three with B.scenario_summary")
    sponsor = "lbo_irr" in names and not dcf        # an LBO / take-private: methods frame the price, not weighted
    if len(used) >= 2 and not sponsor:
        if "weighted_value_per_share" not in names:
            out.append(f"{len(used)} valuation methods ({', '.join(used)}) but no weighting: use B.valuation_summary "
                       "to decide which methods fit and weight them, with the weights as editable inputs")
        else:
            if not any("weights" in c and "100%" in c for c in checks):
                out.append("No check that the valuation weights sum to 100%")
            out += _weighting_gaps(wb)
    return out


def _weighting_gaps(wb) -> list[str]:
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if c.value == "Weight used (%)":
                    hdr = c.row
                    jc = next((x.column for x in ws[hdr] if isinstance(x.value, str)
                               and x.value.lower().startswith("source / justification")), None)
                    out = []
                    r = hdr + 1
                    while ws.cell(row=r, column=1).value not in (None, "Total"):
                        j = ws.cell(row=r, column=jc).value if jc else None
                        if not (isinstance(j, str) and len(j.strip()) >= 20):
                            out.append(f"Weighted method '{ws.cell(row=r, column=1).value}' has no justification")
                        r += 1
                    return out
    return ["Weighted value per share found but no weighting table (Weight used (%) column)"]
