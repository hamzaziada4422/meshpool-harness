"""Do the figures in a memo, report or deck match the workbook they came from? (QA report, MP-04.)

A turn that writes a workbook and a document from it (a memo, a report, a deck) used to end with "Checked the totals
and formulas" even when the memo's total, or a deck's chart value, no longer matched the workbook: the checks looked at
each file alone. This compares them. Every amount written in the documents (a number with a thousands separator, a
decimal part, a currency mark or a percent sign) must be one of the workbook's own values
or stand in a file the person gave, within rounding. A figure that matches none is named under the reply ("1 to look at: a figure in memo.docx does not
match the workbook: 12,450.00"), and the footer never says "all good" over it.

It cannot say which of the two is right, only that they disagree, and it says no more than that. A document with no
amounts, or a turn with no workbook, records nothing: no check ran, so none is claimed.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

from meshpool_harness.docread import decode_text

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
                        for s in shown_series(plot):
                            parts += [f"{v:,.2f}" for v in s.values if isinstance(v, (int, float))]
        return "\n".join(parts)
    if ext == ".pdf":
        from meshpool_harness import pdfium_lock as PL
        with PL.reader(path) as r:
            return "\n".join((p.extract_text() or "") for p in r.pages[:40])
    return decode_text(path.read_bytes())[:400_000]


def shown_series(plot) -> list:
    """The series of a chart that a reader sees. A bridge stands on bars without a fill, and their heights were called figures
    that match nothing in the workbook (buyout case, 26 Dec 2026). The number of a mark that p.bars(mark=) and p.line(mark=) draw is a
    line without a line named "1": what is stored in it is where the circle stands, and the report asked for its source."""
    from pptx.oxml.ns import qn

    def seen(ser):
        pr = ser.find(qn("c:spPr"))
        if pr is None:
            return True
        if plot._element.tag.endswith("}barChart"):
            return pr.find(qn("a:noFill")) is None
        name = "".join(v.text or "" for v in ser.iterfind(f"{qn('c:tx')}//{qn('c:v')}"))
        labels = [d for d in ser.iterfind(f"{qn('c:dLbls')}/{qn('c:dLbl')}") if (x := d.find(qn("c:showSerName"))) is not None and x.get("val") == "1"]
        return not (re.fullmatch(r"\d{1,2}", name) and pr.find(f"{qn('a:ln')}/{qn('a:noFill')}") is not None and len(labels) == 1)
    return [s for s in plot.series if seen(s._element)]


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


def _numbers(path: Path) -> set[float]:
    """Every number in a file the person gave (a release, a mail, their own workbook)."""
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        return workbook_values(path)
    return {round(float(x.replace(",", "")), 2) for x in re.findall(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?",
                                                                    text_of(path)[:2_000_000])}


def compare(workbooks: list[Path], docs: list[Path], given: list[Path] | None = None) -> list[dict]:
    """[{"doc": name, "checked": n, "off": [figures as written]}] for each document that states amounts. A figure that
    stands in a file the person gave is right too: a note beside a model quotes the company's release (blind pairs,
    Dec 2026: the check called a release's revenue wrong because the model holds no such cell)."""
    pool: set[float] = set()
    for w in workbooks:
        try:
            pool |= workbook_values(w)
        except Exception:  # noqa: BLE001 - an unreadable workbook gives no values to compare with
            continue
    if not pool:
        return []
    pool |= {abs(v) for v in pool}                       # -278.0 in the model is "costs 278" in the words and a bar of 278
    own = set(pool)
    for f in given or []:
        try:
            pool |= _numbers(f)
        except Exception:  # noqa: BLE001 - a file that cannot be read gives nothing to compare with
            continue
    out = []
    for d in docs:
        try:
            found = amounts(text_of(d))
        except Exception:  # noqa: BLE001
            continue
        if not found:
            continue
        said = {raw: (val, pct) for raw, val, pct in found}
        if len(said) >= 6 and 3 * sum(_matches(*x, own) for x in said.values()) < len(said):
            continue                                     # not taken from this workbook: a teaser made beside a list of buyers (26 Dec 2026)
        off = list(dict.fromkeys(raw for raw, val, pct in found if not _matches(val, pct, pool)))
        out.append({"doc": d.name, "checked": len(found), "off": off})
    return out


RULE_ROWS = "F2"        # a workbook row whose amount or count does not match the source data it came from
RULE_STALE = "F3"       # a PDF older than the document it was exported from
RULE_CHART = "F4"       # a chart series with no values


# ---- the workbook against the data it was built from (double counts, amounts on the wrong id) ------------------------
_ID_HEAD = re.compile(r"\b(?:id|invoice|inv|ref|reference|code|number|no\.?|#)\b", re.I)
_AMT_HEAD = re.compile(r"amount|total|value|billed|price|revenue|sales|cost|balance|paid|due|net|gross", re.I)
_ID_VAL = re.compile(r"^[A-Za-z]{0,6}[-_ /]?\d{2,}[A-Za-z0-9-]*$")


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
        t = re.sub(r"[$€£¥,\s]|EGP|USD|EUR|GBP|SAR|AED", "", v.strip(), flags=re.I)
        neg = t.startswith("(") and t.endswith(")")
        try:
            x = float(t.strip("()"))
        except ValueError:
            return None
        return -x if neg else x
    return None


def _keyed(path: Path) -> list[tuple[str, dict, int]]:
    """(where, {id: [amounts]}, rows) for each table with an id column and an amount column."""
    out = []
    try:
        tables = _tables(path)
    except Exception:  # noqa: BLE001 - an unreadable file gives nothing to compare
        return out
    for name, head, rows in tables:
        head = [re.sub(r"[_.\-]+", " ", str(h or "")) for h in head]     # invoice_id, Invoice.No, amount-usd
        idc = next((j for j, h in enumerate(head) if _ID_HEAD.search(h)), None)
        amc = next((j for j, h in enumerate(head) if j != idc and _AMT_HEAD.search(h)), None)
        if idc is None or amc is None:
            continue
        m: dict = {}
        n = 0
        for r in rows:
            if idc >= len(r) or amc >= len(r):
                continue
            k = str(r[idc] if r[idc] is not None else "").strip()
            v = _num(r[amc])
            if not k or v is None or not _ID_VAL.match(k):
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


def record(workbooks: list[Path], docs: list[Path], sources: list[Path] | None = None,
           given: list[Path] | None = None) -> list[dict]:
    """Compare and record the result in the turn's checks (checks.py): a pass per matching document, a failure with
    the figures that match nothing; then the workbook against its source data, PDFs against their documents and
    charts for empty series. A deck gets no pass here: deck_trace.py counts how many of its figures were found.
    Returns what compare() found, the other findings after it."""
    from meshpool_harness import checks as CK
    res = compare(workbooks, docs, [*(sources or []), *(given or [])])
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
        if Path(r["doc"]).suffix.lower() == ".pptx":      # the same digits in two swapped rows are no match: deck_trace.py says how many
            continue                                      # figures of a deck were found where they belong
        if not r["off"]:                      # a figure the workbook has no cell for may be the sum of two rows: it proves nothing
            CK.passed("figures_match", label, r["checked"], r["doc"])
    return res + extra
