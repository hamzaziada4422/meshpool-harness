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

import re
from pathlib import Path

DOC_EXT = (".docx", ".pptx", ".md", ".txt", ".csv", ".pdf", ".html")
_AMOUNT = re.compile(
    r"(?<![\w.\-/#:])(?P<cur>[$€£¥]|EGP\s?|USD\s?|EUR\s?|GBP\s?|SAR\s?|AED\s?)?"
    r"(?P<neg>[-−(])?(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d{3,})(?P<pct>\s?%)?(?![\w])", re.I)


def _is_year(raw: str, val: float) -> bool:
    return "," not in raw and "." not in raw and 1900 <= val <= 2100


def amounts(text: str) -> list[tuple[str, float, bool]]:
    """(as written, value, is a percent) for each amount in the text. Years, ids and counts are left out: a bare
    integer counts only with a currency mark or a percent sign."""
    out = []
    for m in _AMOUNT.finditer(text or ""):
        raw, cur, pct = m.group("num"), m.group("cur"), bool(m.group("pct"))
        try:
            val = float(raw.replace(",", ""))
        except ValueError:
            continue
        if _is_year(raw, val):
            continue
        plain_int = "," not in raw and "." not in raw
        if plain_int and not cur and not pct:           # a bare integer is a count, an id or a code, not an amount
            continue
        if re.match(r"\d{1,2}\.\d{1,2}$", raw) and not cur and not pct:   # "3.2", "section 4.1": not an amount
            continue
        out.append((m.group(0).strip(), -val if m.group("neg") in ("-", "−", "(") else val, pct))
    return out


def workbook_values(path: Path) -> set[float]:
    """Every number the workbook holds (stored formula results included), rounded to cents."""
    from openpyxl import load_workbook
    vals: set[float] = set()
    wb = load_workbook(str(path), data_only=True, read_only=True)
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
        from pypdf import PdfReader
        return "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages[:40])
    return path.read_text(encoding="utf-8", errors="replace")[:400_000]


def _matches(val: float, pct: bool, pool: set[float]) -> bool:
    cands = [val, abs(val)] + ([val / 100, abs(val) / 100] if pct else [])
    for c in cands:
        tol = max(0.011, abs(c) * 0.0005)                # a cent, or rounding to four significant figures
        if any(abs(c - v) <= tol for v in pool):
            return True
        if pct and any(abs(c - round(v, 4)) <= 0.0006 for v in pool):   # 12.5% shown for 0.12497
            return True
    for v in pool:                                       # shown in thousands or millions ("1.2m", "12,450" for 12,450,312)
        for unit in (1000.0, 1_000_000.0):
            if abs(v) >= unit and abs(abs(val) - abs(v) / unit) <= max(0.051, abs(v) / unit * 0.005):
                return True
    return False


def compare(workbooks: list[Path], docs: list[Path]) -> list[dict]:
    """[{"doc": name, "checked": n, "off": [figures as written]}] for each document that states amounts."""
    pool: set[float] = set()
    for w in workbooks:
        try:
            pool |= workbook_values(w)
        except Exception:  # noqa: BLE001 - an unreadable workbook gives no values to compare with
            continue
    if not pool:
        return []
    out = []
    for d in docs:
        try:
            found = amounts(text_of(d))
        except Exception:  # noqa: BLE001
            continue
        if not found:
            continue
        off = list(dict.fromkeys(raw for raw, val, pct in found if not _matches(val, pct, pool)))
        out.append({"doc": d.name, "checked": len(found), "off": off})
    return out


RULE = "F1"


def record(workbooks: list[Path], docs: list[Path]) -> list[dict]:
    """Compare and record the result in the turn's checks (checks.py): a pass per matching document, a failure with
    the figures that match nothing. Returns what compare() found."""
    from meshpool_harness import checks as CK
    res = compare(workbooks, docs)
    for r in res:
        label = f"the figures in {r['doc']} match the workbook"
        if r["off"]:
            CK.failed("figures_match", label, len(r["off"]), r["doc"])
            shown = ", ".join(r["off"][:5]) + (f" and {len(r['off']) - 5} more" if len(r["off"]) > 5 else "")
            CK._detail("figures_match", r["doc"], [f"{RULE}: in {r['doc']}, {shown} match no value in the workbook"])
        else:
            CK.passed("figures_match", label, r["checked"], r["doc"])
    return res
