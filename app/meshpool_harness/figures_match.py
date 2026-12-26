"""Do the figures in a memo, report or deck match the workbook they came from? (QA report, MP-04.)

A turn that writes a workbook and a document from it (a memo, a report, a deck) used to end with "Checked the totals
and formulas" even when the memo's total, or a deck's chart value, no longer matched the workbook: the checks looked at
each file alone. This compares them. Every amount written in the documents (a number with a thousands separator, a
decimal part, a currency mark or a percent sign) must be one of the workbook's own values,
within rounding. A figure that matches none is named under the reply ("1 to look at: a figure in memo.docx does not
match the workbook: 12,450.00"), and the footer never says "all good" over it.

It cannot say which of the two is right, only that they disagree, and it says no more than that. A document with no
amounts, or a turn with no workbook, records nothing: no check ran, so none is claimed.
"""
from __future__ import annotations

import io
import time
from bisect import bisect_left, bisect_right
from pathlib import Path
from string import ascii_letters

from engines.sheets.vocab import Words
from meshpool_harness.docread import decode_text

DOC_EXT = (".docx", ".pptx", ".md", ".txt", ".csv", ".pdf", ".html")


def amounts(text: str) -> list[tuple[str, float, bool]]:
    """(as written, value, is a percent) for each amount in the text. Years, ids and counts are left out: a bare
    integer counts only with a currency mark or a percent sign."""
    from engines.sheets import said
    out = []
    for m in said.mentions(text or ""):
        end = m.text.rstrip("%\u066a ")
        tail = end[max((i for i, c in enumerate(end) if c.isdigit()), default=0) + 1:]
        if m.kind in ("x", "bps") or m.scale > 1 and tail[:1].isalpha() or m.kind == "%" and tail:
            continue                                    # "1.35x", "$1.2m": figures.py knows their unit and looks at them
        if not m.sep and (not m.places and (m.kind == "num" or m.n < 100 or 1900 <= m.n <= 2100) or m.kind == "num" and m.n < 100 and m.places <= 2):
            continue                                    # a bare integer is a count, an id or a code, "3.2" may be a section, and "8%" is often the brief's
        out.append((m.text.strip(), -m.n if m.neg else m.n, m.kind == "%"))
    return out


def workbook_values(path: Path) -> set[float]:
    """Every number the workbook holds (stored formula results included), rounded to cents."""
    from meshpool_harness import xl_open
    vals: set[float] = set()
    wb = xl_open.open_rows(path, data_only=True)
    try:
        for ws in wb.worksheets:
            for row in ws.iter_rows(values_only=True):
                for v in row:
                    if isinstance(v, bool) or not isinstance(v, (int, float)):
                        continue
                    vals.add(round(float(v), 2))
    finally:
        wb.close()
    return vals


def text_of(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".docx":
        import docx
        d = docx.Document(str(path))
        parts = [p.text for p in d.paragraphs]
        for t in d.tables:
            for row in t.rows:
                parts += [c.text for c in row.cells]
        return "\n".join(parts)
    if ext == ".pptx":
        from pptx import Presentation
        parts = []
        for slide in Presentation(str(path)).slides:
            for sh in slide.shapes:
                if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                    parts.append(sh.text_frame.text)
                if getattr(sh, "has_table", False) and sh.has_table:
                    parts += [c.text for r in sh.table.rows for c in r.cells]
                if getattr(sh, "has_chart", False) and sh.has_chart:   # the chart's own numbers count too
                    for plot in sh.chart.plots:
                        for s in plot.series:
                            parts += [f"{v:,.2f}" for v in s.values if isinstance(v, (int, float))]
        return "\n".join(parts)
    if ext == ".pdf":
        from meshpool_harness import pdfium_lock as PL
        with PL.reader(path) as r:
            return "\n".join((p.extract_text() or "") for p in r.pages[:40])
    return decode_text(path.read_bytes())[:400_000]


class _Pool:
    """The numbers of the workbooks, sorted: a figure is looked up, not held against each of them."""

    def __init__(self, vals: set[float]):
        self.vals = sorted(vals)
        self.sizes = sorted(abs(v) for v in vals)

    @staticmethod
    def _between(vals: list, lo: float, hi: float) -> list:
        return vals[bisect_left(vals, lo):bisect_right(vals, hi)]

    def has(self, val: float, pct: bool) -> bool:
        for c in [val, abs(val)] + ([val / 100, abs(val) / 100] if pct else []):
            tol = max(0.011, abs(c) * 0.0005)            # a cent, or rounding to four significant figures
            if any(abs(c - v) <= tol for v in self._between(self.vals, c - 2 * tol, c + 2 * tol)):
                return True                              # 12.5% shown for 0.12497 is within a cent too
        x = abs(val)
        for unit in (1000.0, 1_000_000.0):               # shown in thousands or millions ("1.2m", "12,450" for 12,450,312)
            for v in self._between(self.sizes, max(unit, min(x - .06, x / 1.006) * unit), max(x + .06, x / .994) * unit):
                if abs(x - v / unit) <= max(0.051, v / unit * 0.005):
                    return True
        return False


LIMIT = 5.0            # seconds of work for the figures of one turn's files: what is left over is said, not waited for


def _parts(text: str, size: int = 8000):
    """The text in pieces of whole lines."""
    piece, n = [], 0
    for line in text.split("\n"):
        piece.append(line)
        n += len(line)
        if n > size:
            yield "\n".join(piece)
            piece, n = [], 0
    yield "\n".join(piece)


def compare(workbooks: list[Path], docs: list[Path], limit: float = LIMIT) -> list[dict]:
    """[{"doc": name, "checked": n, "off": [figures as written]}] for each document that states amounts; "left": True when time ran out before its end."""
    vals: set[float] = set()
    for w in workbooks:
        try:
            vals |= workbook_values(w)
        except Exception:  # noqa: BLE001 - an unreadable workbook gives no values to compare with
            continue
    if not vals:
        return []
    pool, end = _Pool(vals), time.thread_time() + limit
    out = []
    for d in docs:
        found, left = [], False
        try:
            for part in _parts(text_of(d)):
                if time.thread_time() > end:
                    left = True
                    break
                found += amounts(part)
        except Exception:  # noqa: BLE001
            continue
        if not found and not left:
            continue
        off = list(dict.fromkeys(raw for raw, val, pct in found if not pool.has(val, pct)))
        out.append({"doc": d.name, "checked": len(found), "off": off, **({"left": True} if left else {})})
    return out


RULE = "F1"
RULE_ROWS = "F2"        # a workbook row whose amount or count does not match the source data it came from
RULE_STALE = "F3"       # a PDF older than the document it was exported from
RULE_CHART = "F4"       # a chart series with no values


# ---- the workbook against the data it was built from (double counts, amounts on the wrong id) ------------------------
_ID_HEAD = Words("id; invoice; inv; ref; reference; code; number; no")
_AMT_HEAD = Words("*amount*; *total*; *value*; *billed*; *price*; *revenue*; *sales*; *cost*; *balance*; *paid*; *due*; *net*; *gross*")
_GAPS = str.maketrans("_.-", "   ")             # invoice_id, Invoice.No, amount-usd


def _is_id(k: str) -> bool:
    """INV-1001, A-17, 20431: at most six letters, then a number of two digits or more."""
    mark = k.lstrip(ascii_letters)
    rest = mark[1:] if mark[:1] in ("-", "_", " ", "/") else mark
    return len(k) - len(mark) <= 6 and rest[:2].isdigit() and len(rest) > 1 and all(c.isalnum() and c.isascii() or c == "-" for c in rest)


def _tables(path: Path) -> list[tuple[str, list, list]]:
    """(sheet name, header, rows) for each table in a workbook or CSV: the first row with two or more text cells is
    the header."""
    out = []
    if path.suffix.lower() == ".csv":
        import csv
        rows = list(csv.reader(io.StringIO(decode_text(path.read_bytes()), newline="")))[:20000]
        sheets = [(path.name, rows)]
    else:
        from meshpool_harness import xl_open
        wb = xl_open.open_rows(path, data_only=True)
        try:
            sheets = [(ws.title, [list(r) for r in ws.iter_rows(values_only=True)][:20000]) for ws in wb.worksheets]
        finally:
            wb.close()
    for name, rows in sheets:
        for i, r in enumerate(rows[:15]):
            if sum(1 for c in r if isinstance(c, str) and c.strip()) >= 2:
                out.append((name, [str(c or "").strip() for c in r], rows[i + 1:]))
                break
    return out


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        from engines.sheets import said
        return said.value(v)
    return None


def _keyed(path: Path) -> list[tuple[str, dict, int]]:
    """(where, {id: [amounts]}, rows) for each table with an id column and an amount column."""
    out = []
    try:
        tables = _tables(path)
    except Exception:  # noqa: BLE001 - an unreadable file gives nothing to compare
        return out
    for name, head, rows in tables:
        head = [str(h or "").translate(_GAPS) for h in head]
        idc = next((j for j, h in enumerate(head) if _ID_HEAD.find(h)), None)
        amc = next((j for j, h in enumerate(head) if j != idc and _AMT_HEAD.find(h)), None)
        if idc is None or amc is None:
            continue
        m: dict = {}
        n = 0
        for r in rows:
            if idc >= len(r) or amc >= len(r):
                continue
            k = str(r[idc] if r[idc] is not None else "").strip()
            v = _num(r[amc])
            if not k or v is None or not _is_id(k):
                continue
            m.setdefault(k, []).append(round(v, 2))
            n += 1
        if n >= 2:
            out.append((f"{path.name}" + (f" ({name})" if path.suffix.lower() != ".csv" else ""), m, n))
    return out


def reconcile(workbooks: list[Path], sources: list[Path]) -> list[dict]:
    """QA report (MP-04): a workbook that counted an invoice twice, or put an amount on the wrong invoice id, was shown
    as verified. Each workbook table keyed by ids (INV-1001, A-17 ...) is compared with the source table that shares
    the most ids: an id listed more often than the source lists it, or with another amount, is named. [{"doc",
    "checked", "off": [sentences]}] for each workbook table that matched a source."""
    src = [t for s in sources for t in _keyed(s)]
    out = []
    if not src:
        return out
    for w in workbooks:
        for where, mine, n in _keyed(w):
            best = max(src, key=lambda t: len(set(t[1]) & set(mine)))
            common = set(best[1]) & set(mine)
            if len(common) < max(2, int(0.5 * len(mine))):
                continue                                 # not built from this source
            off = []
            for k in sorted(mine):
                have, want = mine[k], best[1].get(k)
                if want is None:
                    continue
                if len(have) > len(want):
                    off.append(f"{k} is counted {len(have)} times in {where} but appears {len(want)} "
                               f"time{'s' if len(want) != 1 else ''} in {best[0]}")
                elif sorted(have) != sorted(want) and abs(sum(have) - sum(want)) > 0.011:
                    off.append(f"{k} is {_fmt(sum(have))} in {where} but {_fmt(sum(want))} in {best[0]}")
            out.append({"doc": where, "source": best[0], "checked": len(common), "off": off})
    return out


def _fmt(v: float) -> str:
    return f"{v:,.2f}"


# ---- a PDF exported before its document's last change ------------------------------------------------------------------
def stale_pdfs(files: list[Path]) -> list[dict]:
    """A PDF next to a document, deck or workbook of the same name that changed after the PDF was made: the PDF shows
    the old figures (QA report: stale PDFs passed as checked). [{"doc", "off": [sentence]}]."""
    out = []
    for f in files:
        if f.suffix.lower() != ".pdf" or not f.is_file():
            continue
        for ext in (".docx", ".pptx", ".xlsx", ".xlsm", ".md", ".html"):
            src = f.with_suffix(ext)
            try:
                if src.is_file() and src.stat().st_mtime > f.stat().st_mtime + 2:
                    out.append({"doc": f.name, "off": [f"{f.name} is older than {src.name}, so it does not show "
                                                       f"its latest changes"]})
                    break
            except OSError:
                continue
    return out


# ---- a chart series with nothing in it ---------------------------------------------------------------------------------
def empty_series(docs: list[Path]) -> list[dict]:
    """A chart in a deck or document whose series has no values: it draws nothing (QA report: missing chart series
    passed as checked). [{"doc", "checked", "off": [sentence]}] for each file with charts."""
    out = []
    for d in docs:
        if d.suffix.lower() != ".pptx":
            continue
        try:
            from pptx import Presentation
            seen, off = 0, []
            for i, slide in enumerate(Presentation(str(d)).slides, start=1):
                for sh in slide.shapes:
                    if not (getattr(sh, "has_chart", False) and sh.has_chart):
                        continue
                    for plot in sh.chart.plots:
                        for s in plot.series:
                            seen += 1
                            if str(s.name or "").endswith(("(below zero)", " below zero")):
                                continue                    # a waterfall's part under zero: empty when nothing falls there
                            if not [v for v in s.values if isinstance(v, (int, float))]:
                                off.append(f"the chart on slide {i} has a series with no values"
                                           + (f" ({s.name})" if getattr(s, "name", "") else ""))
        except Exception:  # noqa: BLE001
            continue
        if seen:
            out.append({"doc": d.name, "checked": seen, "off": off})
    return out


def record(workbooks: list[Path], docs: list[Path], sources: list[Path] | None = None) -> list[dict]:
    """Compare and record the result in the turn's checks (checks.py): a pass per matching document, a failure with
    the figures that match nothing; then the workbook against its source data, PDFs against their documents and
    charts for empty series. Returns what compare() found, the other findings after it."""
    from meshpool_harness import checks as CK
    res = compare(workbooks, docs)
    extra = []
    for kind, rule, rows, what in (("figures_rows", RULE_ROWS, reconcile(workbooks, list(sources or [])),
                                    "the workbook matches its source data"),
                                   ("figures_stale", RULE_STALE, stale_pdfs(docs), "the PDF is up to date"),
                                   ("figures_chart", RULE_CHART, empty_series(docs), "every chart series has values")):
        for r in rows:
            label = f"{what} ({r['doc']})"
            if r["off"]:
                CK.failed(kind, label, len(r["off"]), r["doc"])
                CK._detail(kind, r["doc"], [f"{rule}: {x}" for x in r["off"][:6]])
            elif r.get("checked"):
                CK.passed(kind, label, r["checked"], r["doc"])
            extra.append(dict(r, kind=kind))
    for r in res:
        label = f"the figures in {r['doc']} match the workbook"
        if r["off"]:
            CK.failed("figures_match", label, len(r["off"]), r["doc"])
            shown = ", ".join(r["off"][:5]) + (f" and {len(r['off']) - 5} more" if len(r["off"]) > 5 else "")
            CK._detail("figures_match", r["doc"], [f"{RULE}: in {r['doc']}, {shown} match no value in the workbook"])
        elif r["checked"]:
            CK.passed("figures_match", label, r["checked"], r["doc"])
        if r.get("left"):
            CK.not_checked("figures_match", "the figures in the last part against the workbook" if r["checked"] else "the figures against the workbook", "the files are too long to compare in full", r["doc"])
    return res + extra
