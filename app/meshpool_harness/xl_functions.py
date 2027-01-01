"""Which Excel functions the LibreOffice in use works out, by trying them.

The guides used to forbid XLOOKUP, LET and the rest by name, because one LibreOffice couldn't work them out, and the audit called them a fault of the
file. The app brings a newer LibreOffice with its updates, so no list of names stays true. works(name) puts the function in a small workbook, has it
recalculated, compares the result with the right one, and remembers the answer for that build of LibreOffice:

    True    it gives the right result here
    False   it doesn't. That says nothing against the file: Excel works it out when it is new enough
    None    it could not be tried: no LibreOffice, a run that failed, or a function nobody can judge without knowing its arguments

From a shell, the whole table (as Markdown) or the functions named:

    python -m meshpool_harness.xl_functions
    python -m meshpool_harness.xl_functions XLOOKUP LET
"""
from __future__ import annotations

import datetime
import hashlib
import os
import re
import sys
import tempfile
import time
from pathlib import Path

if __name__ == "__main__" and not __package__:              # started by its path: the app's own folder comes first, not this one
    sys.path[0] = str(Path(__file__).resolve().parents[1])

# name: (the first Excel that has it, the formula as the file must hold it, the right result). A list of rows is a result over several cells.
# K is the sheet of figures below. Excel stores a function newer than 2007 with a prefix, which its own window hides: _xlfn. for most, _xlfn._xlws. for
# FILTER and SORT, _xlpm. for the names inside LET and LAMBDA, and none at all for NETWORKDAYS.INTL and WORKDAY.INTL.
FIGURES = ((1, 10, 3, 40000, -100), (2, 20, 1, 40365, 110), (3, 30, 2, None, None))
TRIED = {
    "SUM": (2007, "SUM(K!A1:A3)", 6),
    "INDEX": (2007, "INDEX(K!B1:B3,2)", 20),
    "MATCH": (2007, "MATCH(2,K!A1:A3,0)", 2),
    "VLOOKUP": (2007, "VLOOKUP(2,K!A1:B3,2,FALSE)", 20),
    "SUMIFS": (2007, "SUMIFS(K!B1:B3,K!A1:A3,2)", 20),
    "SUMPRODUCT": (2007, "SUMPRODUCT(K!A1:A3,K!B1:B3)", 140),
    "IFERROR": (2007, "IFERROR(1/0,3)", 3),
    "NPV": (2007, "NPV(0.1,110)", 100),
    "XNPV": (2007, "XNPV(0.21,K!E1:E2,K!D1:D2)", -9.0909090909),
    "XIRR": (2007, "XIRR(K!E1:E2,K!D1:D2)", 0.1),
    "EOMONTH": (2007, "EOMONTH(40000,0)", 40025),
    "TRANSPOSE": (2007, "TRANSPOSE(K!A1:A3)", [[1, 2, 3]]),
    "AGGREGATE": (2010, "_xlfn.AGGREGATE(9,6,K!A1:A3)", 6),
    "STDEV.S": (2010, "_xlfn.STDEV.S(K!A1:A3)", 1),
    "PERCENTILE.INC": (2010, "_xlfn.PERCENTILE.INC(K!A1:A3,0.5)", 2),
    "RANK.EQ": (2010, "_xlfn.RANK.EQ(2,K!A1:A3)", 2),
    "NORM.S.DIST": (2010, "_xlfn.NORM.S.DIST(0,TRUE)", 0.5),
    "NETWORKDAYS.INTL": (2010, "NETWORKDAYS.INTL(40000,40006)", 5),
    "WORKDAY.INTL": (2010, "WORKDAY.INTL(40000,5)", 40007),
    "IFNA": (2013, "_xlfn.IFNA(NA(),7)", 7),
    "XOR": (2013, "_xlfn.XOR(TRUE,FALSE)", True),
    "DAYS": (2013, "_xlfn.DAYS(10,3)", 7),
    "RRI": (2013, "_xlfn.RRI(2,100,121)", 0.1),
    "PDURATION": (2013, "_xlfn.PDURATION(0.1,100,121)", 2),
    "NUMBERVALUE": (2013, '_xlfn.NUMBERVALUE("1,5",",",".")', 1.5),
    "FORMULATEXT": (2013, "_xlfn.FORMULATEXT(K!F1)", "=A1"),
    "FORECAST.LINEAR": (2016, "_xlfn.FORECAST.LINEAR(4,K!B1:B3,K!A1:A3)", 40),
    "TEXTJOIN": (2019, '_xlfn.TEXTJOIN("-",TRUE,K!A1:A3)', "1-2-3"),
    "CONCAT": (2019, '_xlfn.CONCAT("a",K!A1:A3)', "a123"),
    "IFS": (2019, "_xlfn.IFS(1>2,1,TRUE,2)", 2),
    "SWITCH": (2019, '_xlfn.SWITCH(2,1,"a",2,"b")', "b"),
    "MAXIFS": (2019, "_xlfn.MAXIFS(K!B1:B3,K!A1:A3,2)", 20),
    "MINIFS": (2019, "_xlfn.MINIFS(K!B1:B3,K!A1:A3,2)", 20),
    "XLOOKUP": (2021, "_xlfn.XLOOKUP(2,K!A1:A3,K!B1:B3)", 20),
    "XMATCH": (2021, "_xlfn.XMATCH(2,K!A1:A3)", 2),
    "LET": (2021, "_xlfn.LET(_xlpm.x,2,_xlpm.x+1)", 3),
    "FILTER": (2021, "_xlfn._xlws.FILTER(K!A1:A3,K!B1:B3>15)", [[2], [3]]),
    "SORT": (2021, "_xlfn._xlws.SORT(K!C1:C3)", [[1], [2], [3]]),
    "SORTBY": (2021, "_xlfn.SORTBY(K!B1:B3,K!C1:C3)", [[20], [30], [10]]),
    "UNIQUE": (2021, "_xlfn.UNIQUE(K!G1:G3)", [[5], [6]]),
    "SEQUENCE": (2021, "_xlfn.SEQUENCE(3)", [[1], [2], [3]]),
    "RANDARRAY": (2021, "_xlfn.RANDARRAY(2,1,5,5)", [[5], [5]]),
    "LAMBDA": (2024, "_xlfn.LAMBDA(_xlpm.x,_xlpm.x+1)(2)", 3),
    "REDUCE": (2024, "_xlfn.REDUCE(0,K!A1:A3,_xlfn.LAMBDA(_xlpm.a,_xlpm.b,_xlpm.a+_xlpm.b))", 6),
    "BYROW": (2024, "_xlfn.BYROW(K!A1:B3,_xlfn.LAMBDA(_xlpm.r,SUM(_xlpm.r)))", [[11], [22], [33]]),
    "TAKE": (2024, "_xlfn.TAKE(K!A1:A3,2)", [[1], [2]]),
    "DROP": (2024, "_xlfn.DROP(K!A1:A3,1)", [[2], [3]]),
    "CHOOSECOLS": (2024, "_xlfn.CHOOSECOLS(K!A1:B3,2)", [[10], [20], [30]]),
    "CHOOSEROWS": (2024, "_xlfn.CHOOSEROWS(K!A1:B3,2)", [[2, 20]]),
    "VSTACK": (2024, "_xlfn.VSTACK(K!A1:A2,K!B1:B2)", [[1], [2], [10], [20]]),
    "HSTACK": (2024, "_xlfn.HSTACK(K!A1:A2,K!B1:B2)", [[1, 10], [2, 20]]),
    "TOCOL": (2024, "_xlfn.TOCOL(K!A1:B2)", [[1], [10], [2], [20]]),
    "TEXTBEFORE": (2024, '_xlfn.TEXTBEFORE("a-b","-")', "a"),
    "TEXTAFTER": (2024, '_xlfn.TEXTAFTER("a-b","-")', "b"),
    "TEXTSPLIT": (2024, '_xlfn.TEXTSPLIT("a-b","-")', [["a", "b"]]),
}
# never started just to see: they reach out of the workbook
_OUTSIDE = frozenset(("WEBSERVICE", "IMAGE", "DDE", "RTD", "CALL", "REGISTER.ID", "SQL.REQUEST", "STOCKHISTORY", "COPILOT", "PY", "TRANSLATE", "DETECTLANGUAGE"))
_PREFIX = re.compile(r"^(?:_xlfn\.|_xlws\.)+", re.I)
_NAME = re.compile(r"[A-Z][A-Z0-9]*(?:\.[A-Z0-9]+)*")
AGAIN_AFTER = 60.0                      # seconds before LibreOffice is asked again after a run that failed

_known: dict = {}                       # {build: {name: (works, what it gave)}}
_failed: dict = {}                      # {build: when the last run failed}


def bare(name) -> str:
    """The function's name as Excel shows it: "XLOOKUP" for "_xlfn.XLOOKUP" and "xlookup"."""
    return _PREFIX.sub("", str(name or "").strip()).upper()


def newer(formula) -> list[str]:
    """The functions of a formula that came after Excel 2007, each once, by the name Excel shows. Not an add-in's or a company's own (BDP)."""
    from openpyxl.formula import Tokenizer
    f = getattr(formula, "text", formula)
    if not isinstance(f, str) or not f.lstrip().startswith("="):
        return []
    try:
        called = [t.value[:-1] for t in Tokenizer(f.lstrip()).items if t.type == "FUNC" and t.subtype == "OPEN"]
    except Exception:  # noqa: BLE001 - a formula it can't take apart
        return []
    return list(dict.fromkeys(bare(n) for n in called if bare(n) and (_PREFIX.match(n) or TRIED.get(bare(n), (2007,))[0] > 2007)))


def not_only_figures(formula: str) -> str:
    """What in a formula does more than work out figures of its own workbook, in words: a function that fetches, sends, links or runs something, one that Excel
    doesn't have, a reference into another workbook or to another program (cmd|'/c ...'!A1). "" when there is nothing of the kind."""
    from openpyxl.formula import Tokenizer
    from openpyxl.utils import FORMULAE
    for t in Tokenizer(formula).items:
        if t.type == "FUNC" and t.subtype == "OPEN":
            n = bare(t.value[:-1])
            if n in _OUTSIDE or n in ("HYPERLINK", "INDIRECT", "FILTERXML", "ENCODEURL", "INFO", "CELL") or n.startswith("CUBE") or n not in FORMULAE and n not in TRIED:
                return n
        elif t.type == "OPERAND" and t.subtype == "RANGE" and re.search(r"[!|\[\]\\/]", t.value) or t.type not in ("FUNC", "OPERAND", "SEP", "PAREN", "ARRAY", "ARRAYROW", "WHITE-SPACE") and "|" in t.value:
            return t.value
    return ""


def prefix(name) -> str:
    """What stands before the function's name in the file: "_xlfn." for XLOOKUP, "_xlfn._xlws." for FILTER, "" for one that needs nothing or isn't known here.
    Without it Excel shows #NAME?, though the formula looks right."""
    n = bare(name)
    m = re.search(rf"((?:_xlfn\.|_xlws\.)+){re.escape(n)}\(", TRIED[n][1]) if n in TRIED else None
    return m[1] if m else ""


def prefixed(formula: str) -> str:
    """The formula with the prefix before each newer function that lacks it. "" for LET and LAMBDA: the names inside them need one of their own."""
    from openpyxl.formula import Tokenizer
    got = Tokenizer(formula)
    for t in got.items:
        if t.type == "FUNC" and t.subtype == "OPEN" and prefix(t.value[:-1]) and not _PREFIX.match(t.value):
            if bare(t.value[:-1]) in ("LET", "LAMBDA"):
                return ""
            t.value = prefix(t.value[:-1]) + t.value
    return got.render()


def since(name) -> int | None:
    """The first Excel (its year) that has the function; None when this file doesn't know."""
    return TRIED[bare(name)][0] if bare(name) in TRIED else None


def works(name) -> bool | None:
    """Does the LibreOffice in use work this function out? See the head of this file."""
    n = bare(name)
    return _tried(n)[0] if _NAME.fullmatch(n) and n not in _OUTSIDE else None


def gives(name) -> str:
    """What the trial showed ("20", "#NAME?"); "" when it could not be tried."""
    n = bare(name)
    return _tried(n)[1] if _NAME.fullmatch(n) and n not in _OUTSIDE else ""


def _tried(n: str) -> tuple:
    build = _build()
    if build is None:
        return None, ""
    known = _known.setdefault(build, _remembered(build))
    if n not in known:
        if time.monotonic() - _failed.get(build, -AGAIN_AFTER) < AGAIN_AFTER:
            return None, ""
        got = _run(_trials(list(TRIED) if n in TRIED else [n]), build)      # the known ones all at once: one start of LibreOffice for the lot
        if got is None:
            _failed[build] = time.monotonic()
            return None, ""
        known.update(got)
        _remember(build, known)
    return tuple(known.get(n, (None, "")))


# ------------------------------------------------------------------------------------------------ the trial
def _trials(names) -> dict:
    """{name: [(formula, right result)]}. A function without a line in TRIED is called with none to four ones: enough to see whether it is known."""
    out = {}
    for n in names:
        if n in TRIED:
            out[n] = [TRIED[n][1:]]
        else:
            args = [",".join("1" * k) for k in range(5)]
            out[n] = [(f"{p}{n}({a})", None) for p in ("_xlfn.", "") for a in args]
    return out


def _run(trials: dict, build: str) -> dict | None:
    """{name: (works, what it gave)} after one recalculation, or None when there was none."""
    from openpyxl import Workbook
    from openpyxl.utils import get_column_letter as letter
    from openpyxl.worksheet.formula import ArrayFormula

    from engines.sheets import qa
    from meshpool_harness.core.swallowed import swallowed
    wb = Workbook()
    k = wb.active
    k.title = "K"
    for row in FIGURES:
        k.append(row)
    k["F1"] = "=A1"
    for i, v in enumerate((5, 5, 6), 1):
        k.cell(i, 7, v)
    k["A9"] = build                                         # LibreOffice's answers are kept by the bytes of the file
    ws = wb.create_sheet("Tried")
    at, column = {}, 1
    for n, forms in trials.items():
        for formula, right in forms:
            rows, wide = (len(right), len(right[0])) if isinstance(right, list) else (1, 1)
            ref = f"{letter(column)}1:{letter(column + wide - 1)}{rows}"
            ws.cell(1, column, ArrayFormula(ref, "=" + formula) if isinstance(right, list) else "=" + formula)
            at.setdefault(n, []).append((column, rows, wide, right))
            column += wide + 1
    with tempfile.TemporaryDirectory(prefix="xlfn_") as tmp:
        path = os.path.join(tmp, "functions.xlsx")
        wb.save(path)
        try:
            values, _why = qa.values_or_why(path)
        except Exception as e:  # noqa: BLE001 - an audit that asks about a function never stops on the asking
            swallowed(e, "xl_functions.trial")
            return None
    if values is None:
        return None
    ws = values["Tried"]
    return {n: _judged([([[_plain(ws.cell(r, c + j).value) for j in range(wide)] for r in range(1, rows + 1)], right) for c, rows, wide, right in cells])
            for n, cells in at.items()}


def _plain(v):
    """A date as the number Excel keeps for it."""
    from openpyxl.utils.datetime import to_excel
    return to_excel(v) if isinstance(v, (datetime.date, datetime.time, datetime.timedelta)) else v


def _judged(got) -> tuple:
    """(works, what it gave) from [(rows of values, right result)]."""
    if len(got) == 1 and got[0][1] is not None:
        rows, right = got[0]
        want = right if isinstance(right, list) else [[right]]
        shown = "; ".join(", ".join("" if v is None else f"{v:.6g}" if isinstance(v, float) else str(v) for v in r) for r in rows)
        errors = {v for r in rows for v in r if isinstance(v, str) and v.startswith("#")}
        return all(_same(v, w) for r, s in zip(rows, want) for v, w in zip(r, s)), sorted(errors)[0] if errors else shown
    values = [rows[0][0] for rows, _right in got]
    good = [v for v in values if v is not None and not (isinstance(v, str) and v.startswith("#"))]
    if good:
        return True, str(good[0])
    if all(v == "#NAME?" for v in values):
        return False, "#NAME?"
    return None, ""                                         # known, but wrongly called: nobody can say from here


def _same(v, right) -> bool:
    if isinstance(right, (bool, str)) or isinstance(v, str) or v is None:
        return v == right
    return abs(v - right) < 1e-6 * max(1.0, abs(right))


# ------------------------------------------------------------------------------------------------ the build, and what is remembered of it
def _build() -> str | None:
    """A name for the LibreOffice in use that changes with every update; None when there is none. Its program file alone won't do: on Linux it is a
    script with the same date and size in every version, so the files beside it that hold the version count too."""
    from meshpool_harness import office_runtime
    exe = office_runtime.find_soffice()
    if not exe:
        return None
    h = hashlib.sha256(repr((FIGURES, TRIED)).encode())      # another table of trials in a later meshpool: tried again
    try:
        real = Path(exe).resolve()
        st = real.stat()
        h.update(repr((str(real), st.st_size, st.st_mtime_ns)).encode())
        for beside in (real.parent / "versionrc", real.parent / "version.ini", real.parent.parent / "Resources" / "versionrc"):
            if beside.is_file():
                h.update(beside.read_bytes())
        binary = real.parent / "soffice.bin"
        if binary.is_file():
            h.update(repr((binary.stat().st_size, binary.stat().st_mtime_ns)).encode())
    except OSError:
        return None
    return h.hexdigest()[:32]


def _file() -> Path:
    from meshpool_harness import config
    return config.home() / "cache" / "xl_functions.json"


def _remembered(build: str) -> dict:
    from meshpool_harness import fsio
    try:
        d = fsio.read_json(_file(), {})
        got = d.get("tried") if isinstance(d, dict) and d.get("build") == build else {}
        return {str(n): (v[0], str(v[1])) for n, v in got.items() if v[0] in (True, False, None)}
    except Exception:  # noqa: BLE001 - a file that can't be read is a trial to do again
        return {}


def _remember(build: str, known: dict) -> None:
    from meshpool_harness import fsio
    try:
        _file().parent.mkdir(parents=True, exist_ok=True)
        fsio.atomic_write_json(_file(), {"build": build, "tried": known})
    except OSError:
        pass                                                # a full or locked disk: tried again next time


# ------------------------------------------------------------------------------------------------ the table
def version() -> str:
    """"LibreOffice 24.2.7.2 420(Build:2)", as the program says it itself."""
    from meshpool_harness import lo_run, office_runtime
    exe = office_runtime.find_soffice()
    if not exe:
        return ""
    com = Path(exe).with_suffix(".com")                     # Windows: soffice.exe prints nothing
    try:
        r = lo_run.watched_run([str(com) if com.is_file() else exe, "--version"], 30, capture_output=True, text=True)
        return next((x.strip() for x in (r.stdout or "").splitlines() if x.strip()), "")
    except Exception:  # noqa: BLE001 - the table is as good without it
        return ""


def _word(name) -> str:
    return {True: "yes", False: "no", None: "not tried"}[works(name)]


def table() -> str:
    """Every function of TRIED with what this LibreOffice gives, as Markdown."""
    rows = [f"| {n} | {y} | `={f}` | {_word(n)} | {gives(n).replace('|', '/') or '-'} |" for n, (y, f, _right) in TRIED.items()]
    return "\n".join([f"Tried on {version() or 'a LibreOffice that does not say its version'}, {sys.platform}.", "",
                      "| Function | First Excel | Written in the file as | Calculated here | Gives |", "|---|---|---|---|---|", *rows])


def line(name) -> str:
    """One function in one sentence, for whoever writes the formula."""
    n = bare(name)
    said = {True: "calculated here", False: f"not calculated here ({gives(n) or 'no value'})", None: "could not be tried here"}[works(n)]
    known = f"; needs Excel {since(n)} or newer; written ={TRIED[n][1].replace('K!', '')}" if n in TRIED else ""
    spills = "; its result fills several cells: write it with ArrayFormula over all of them" if n in TRIED and isinstance(TRIED[n][2], list) else ""
    return f"{n}: {said}{known}{spills}"


def main(names) -> int:
    from meshpool_harness import office_runtime
    if (why := office_runtime.unavailable_reason()):
        print(f"Nothing could be tried: {why}")
        return 1
    print("\n".join(line(n) for n in names) if names else table())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
