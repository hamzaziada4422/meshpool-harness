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
import unicodedata
from collections import Counter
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
    that match nothing in the workbook (buyout case, 26 Dec 2026)."""
    from pptx.oxml.ns import qn
    return [s for s in plot.series if not plot._element.tag.endswith("}barChart")
            or (pr := s._element.find(qn("c:spPr"))) is None or pr.find(qn("a:noFill")) is None]


def series_values(series) -> list:
    """What python-pptx gives as series.values, read in one go: it looks through the whole series again for every point."""
    from pptx.chart.series import XySeries
    from pptx.oxml.ns import qn
    val = series._element.yVal if isinstance(series, XySeries) else series._element.val
    points: dict = {}
    for p in val.iter(qn("c:pt")) if val is not None else ():
        points.setdefault(p.get("idx"), p.findtext(qn("c:v")))
    return [float(points[str(i)]) if str(i) in points else None for i in range(val.ptCount_val)] if val is not None else []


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


_MOVES = re.compile(r"paid|balance|due|open|outstanding", re.I)          # as it stood on one day, days overdue too: the same heading in two files proves nothing


class _Row(dict):
    """The amounts of a row, {column: amount}. whole: all its cells, as text."""
    whole = ()


def _keyed(path: Path) -> list[tuple[str, dict, dict]]:
    """(where, {id: its rows as {column: amount}}, {column: heading}) for each table with an id column and amount columns."""
    out = []
    try:
        tables = _tables(path)
    except Exception:  # noqa: BLE001 - an unreadable file gives nothing to compare
        return out
    for name, head, rows in tables:
        head = [" ".join(re.sub(r"[\W_]+", " ", str(h or "")).split()).lower() or str(h or "") for h in head]     # invoice_id, Invoice.No, *Amount
        idc = next((j for j, h in enumerate(head) if _ID_HEAD.search(h)), None)
        cols = [j for j, h in enumerate(head) if j != idc and _AMT_HEAD.search(h)][:12]
        if idc is None or not cols:
            continue
        m: dict = {}
        for r in rows:
            k = str(r[idc] if idc < len(r) and r[idc] is not None else "").strip()
            row = _Row({j: round(v, 2) for j in cols if j < len(r) for v in [_num(r[j])] if v is not None})
            row.whole = tuple(str("" if x is None else x).strip() for x in r)
            if row and _ID_VAL.match(k):
                m.setdefault(k, []).append(row)
        if sum(map(len, m.values())) >= 2:
            out.append((f"{path.name}" + (f" ({name})" if path.suffix.lower() != ".csv" else ""), m, {j: head[j] for j in cols}))
    return out


def _sums(rows: list, col: int) -> set[float]:
    """What the rows of one id come to in a column, without its sign (a bank writes what was paid out with a minus), and that without
    its credit notes. Empty when the column has nothing there."""
    vals = [r[col] for r in rows if col in r]
    return {round(abs(sum(x)), 2) for x in (vals, [v for v in vals if v > 0]) if x}


def reconcile(workbooks: list[Path], sources: list[Path]) -> list[dict]:
    """QA report (MP-04): a workbook that counted an invoice twice, or put an amount on the wrong invoice id, was shown
    as verified. Each workbook table keyed by ids (INV-1001, A-17 ...) is compared with the source table that shares
    the most ids: an id listed more often than the source lists it, or with another amount, is named. [{"doc",
    "checked", "off": [sentences]}] for each workbook table that matched a source.
    An amount is only held against one of the same heading, and only when at least half of the ids agree there: a ledger's Net is not what
    came in at the bank, and a column that differs in most rows is of another day or unit. A figure of the source that stands in any
    amount column of the row is right."""
    src = [t for s in sources for t in _keyed(s)]
    out = []
    if not src:
        return out

    def same(a: set, b: set) -> bool:
        return any(x and abs(x - y) <= 0.011 for x in a for y in b)
    for w in workbooks:
        for where, mine, heads in _keyed(w):
            best = max(src, key=lambda t: len(set(t[1]) & set(mine)))
            common = sorted(set(best[1]) & set(mine))
            if len(common) < max(2, int(0.5 * len(mine))):
                continue                                 # not built from this source
            have = {k: {c: _sums(mine[k], c) for c in heads} for k in common}
            want = {k: {d: _sums(best[1][k], d) for d in best[2]} for k in common}
            # the invoice's own total on each of its lines, which are not the same line: {id: the columns it stands in}
            lines = {k: mine[k] for k in common if len(mine[k]) > 1}
            each = {k: cs for k, t in lines.items() if len({r.whole for r in t}) > 1
                    for cs in [{c for c in heads if len({r.get(c) for r in t}) == 1 and any(same({t[0].get(c) or 0}, x) for x in want[k].values())}] if cs}
            way = {c for c in heads if 2 * sum(c in cs for cs in each.values()) > len(lines)}       # the table's way: most of them have it so
            for k, t in lines.items():
                for c in way:
                    if len({r.get(c) for r in t}) == 1:
                        have[k][c] |= _sums(t[:1], c)
            agree = {(c, d): sum(same(have[k][c], want[k][d]) for k in common) for c in heads for d in best[2]}
            both = {(c, d): {(x, y) for k in common for x in have[k][c] for y in want[k][d]} for c, d in agree if heads[c] == best[2][d] or len(agree) == 1}

            def swapped(k: str, at: tuple) -> bool:      # another id has this one's amount, and this one that id's
                return any((y, x) in both[at] for x in have[k][at[0]] for y in want[k][at[1]])
            fits = {at: sum(same(have[k][at[0]], want[k][at[1]]) or swapped(k, at) for k in common) for at in both}
            pair = next((at for at, n in fits.items() if heads[at[0]] == best[2][at[1]] and not _MOVES.search(heads[at[0]]) and 2 * n >= len(common)), None)
            if pair and any(n > fits[pair] and heads[c] != best[2][d] for (c, d), n in agree.items()):
                pair = None                              # "Amount" in both, but the source's is this file's Gross
            one = next(iter(agree)) if len(agree) == 1 else None
            off, right = [], 0
            twice = {k for k, t in lines.items() if not way and len({r.whole for r in t}) < len(t)}      # a row there again, cell for cell
            for k in common:
                rows, theirs = mine[k], best[1][k]
                if k in each or any(same(have[k][c], want[k][d]) for c, d in ([pair] if pair else agree)):
                    right += 1
                    continue
                if len(rows) > len(theirs) and k in twice and any(
                        [r.get(c) for r in rows].count(v) > [t.get(d) for t in theirs].count(v) for c, d in agree for v in {t[d] for t in theirs if d in t} if v):
                    off.append(f"{k} is counted {len(rows)} times in {where} but appears {len(theirs)} "
                               f"time{'s' if len(theirs) != 1 else ''} in {best[0]}")
                    continue
                use = pair
                if use and (any(same(x, want[k][use[1]]) for x in have[k].values()) or any(same(have[k][use[0]], x) for x in want[k].values())):
                    use = None                           # the figure stands in the row, under another heading
                elif not use and one and swapped(k, one):
                    use = one                            # one amount in each file, and two ids have each other's
                a, b = ([r[c] for r in t if c in r] for t, c in zip((rows, theirs), use)) if use else ([], [])
                if use and use[0] in way and len(set(a)) == 1:
                    a = a[:1]
                # listed more than once in the source: a copy or an older amount may have been left out, and nobody can tell from here
                if len(b) > 1 and (same({sum(a)}, set(b)) or set(a) == set(b) and len(a) < len(b)):
                    continue
                if a and b and abs(sum(a) - sum(b)) > (0.5 if sum(a) % 1 == 0 else 0.011):       # kept in whole units: rounded
                    off.append(f"{k} is {_fmt(sum(a))} in {where} but {_fmt(sum(b))} in {best[0]}")
            if off or right:
                out.append({"doc": where, "source": best[0], "checked": right, "off": off})
    return out


def _fmt(v: float) -> str:
    return f"{v:,.2f}"


# ---- a PDF exported before its document's last change ------------------------------------------------------------------
_FIGURE = re.compile(r"\d[\d.,'’]*")
_GROUPED = re.compile(r"(?<![\d.,])\d{1,3}(?: \d{3})+(?!\d)")
_WELL = re.compile(r"(\d{1,3}(?:,\d{3})*|\d+)(\.\d+)?")


def _flat(text: str) -> str:
    from meshpool_harness import numnorm as N
    return N.digits(unicodedata.normalize("NFKC", text or ""))


def _figures(text: str) -> list[str]:
    return [x.rstrip(".,'’") for x in _FIGURE.findall(_flat(text))]


def _bare(figure: str) -> str:
    return re.sub(r"\D", "", figure)                     # 1,284.50 and 1.284,50 are the same figure


def _shown(v: float, pdf: list[str]) -> bool:
    """Whether a value stands in the PDF's figures with as many digits as fitted."""
    near = ((float(x.replace(",", "")), len(x.partition(".")[2])) for x in pdf if _WELL.fullmatch(x))
    return any((d or abs(v) >= 10 or v == int(v)) and abs(abs(v) - x) <= 0.5001 * 10 ** -d for x, d in near)


class _Pdf:
    """The figures in a PDF's text, each to be found as often as it stands there."""

    def __init__(self, text: str):
        self.seen, self.letters = _figures(text), re.sub(r"[\W\d_]+", "", _flat(text)).casefold()
        self.have = Counter(map(_bare, self.seen))
        self.there, bits = set(self.have), re.findall(r"\d+", _flat(text))
        # 1 284 560, 555-0199, and 37,037,034 broken in a narrow cell: one figure in up to six pieces
        self.pieces = {"".join(bits[i:i + n]) for i in range(len(bits)) for n in range(2, 7)}

    def has(self, *ways: str) -> bool:
        """Whether a figure is there, written in one of these ways (2.5 goes to 2 or to 3)."""
        cut = [w for w in ways if len(w) >= 4 and w not in self.there and w in self.pieces]
        if len(set(ways)) > 1 or cut:
            return bool(cut) or any(w in self.there for w in ways)
        self.have[ways[0]] -= 1
        return self.have[ways[0]] >= 0


def _sheets_same(src: Path, pdf: _Pdf) -> bool:
    """Whether every figure of the printed sheets is in the PDF. A sheet whose words are not in the PDF was not printed."""
    from openpyxl import load_workbook
    from openpyxl.utils.cell import range_boundaries

    from meshpool_harness.ui.previews import _number
    wb, made, printed = load_workbook(src, data_only=True), load_workbook(src), False
    for ws in (ws for ws in wb.worksheets if ws.sheet_state == "visible"):
        shut = {c for d in ws.column_dimensions.values() if d.hidden for c in range(d.min or 0, (d.max or 0) + 1)}
        areas = [range_boundaries(a.rpartition("!")[2].replace("$", "")) for a in str(ws.print_area or "").split(",") if a]
        cells = [c for r in ws.iter_rows() for c in r if c.column not in shut and not ws.row_dimensions[c.row].hidden
                 and (not areas or any(a[0] <= c.column <= a[2] and a[1] <= c.row <= a[3] for a in areas))]
        words = {w for c in cells if isinstance(c.value, str) and (w := re.sub(r"[\W\d_]+", "", _flat(c.value)).casefold())}
        nums = [c for c in cells if isinstance(c.value, (int, float)) and not isinstance(c.value, bool)
                and (c.value or ws.sheet_view.showZeros is not False)]
        if any(c.value is None and made[ws.title][c.coordinate].data_type == "f" for c in cells):      # never worked out
            return False
        if not nums or 2 * sum(w in pdf.letters for w in words) < len(words):
            continue
        printed = True
        for c in nums:
            ways = [[_bare(x) for x in _figures(_number(c.value * k, c.number_format))] for k in (1, 1 + 1e-9, 1 - 1e-9)]      # a half goes either way
            if not all(pdf.has(*w) for w in zip(*ways)) \
                    and not (re.search(r"General|[eE?/]", str(c.number_format)) and _shown(c.value, pdf.seen)):
                return False
    return printed


def _paper_text(src: Path) -> tuple[str, list[float]]:
    """(the words on the printed pages of a document or deck, the values of its charts). Not hidden text, the second copy of
    a text box, a field (a date, a page number) or a contents list, which are worked out again when the file is printed."""
    if src.suffix.lower() == ".docx":
        import docx
        roots, charts = [docx.Document(str(src)).element.body], []
    else:
        from pptx import Presentation
        slides = [s for s in Presentation(str(src)).slides if s._element.get("show") != "0"]
        roots, charts = [s._element for s in slides], [
            float(v) for s in slides for rel in s.part.rels.values() if rel.reltype.endswith("/chart")
            for plot in rel.target_part.chart.plots for x in shown_series(plot) for v in x.values if isinstance(v, (int, float))]
    own = ".//*[local-name()='t'][not(ancestor::*[local-name()='Fallback' or local-name()='fld' or local-name()='fldSimple'] or " \
          "../*/*[local-name()='vanish'] or ancestor::*/*[local-name()='pPr']/*[local-name()='pStyle'][starts-with(@*, 'TOC')])]"
    field, deep = set(), 0
    for e in (e for r in roots for e in r.iter("{*}fldChar", "{*}t")):           # a field of Word is a begin mark, its text and an end mark
        kind = next((v for k, v in e.attrib.items() if k.endswith("}fldCharType")), "")
        deep = max(0, deep + {"begin": 1, "end": -1}.get(kind, 0))
        if deep:
            field.add(e)
    return "\n".join("".join(t.text or "" for t in p.xpath(own) if t not in field and next(t.iterancestors(p.tag)) is p)
                     for r in roots for p in r.iter("{*}p")), charts


def _words(text: str) -> Counter:
    """Words by their letters in any order: an Arabic page gives lam alef the other way round."""
    return Counter("".join(sorted(w)) for w in re.findall(r"[^\W\d_]+", _flat(text).casefold()))


class _Beside:
    """What the pages of a document or deck show beside the text of `_paper_text`: headers, footers, notes, the heading of a table on every
    page, fields, the contents list, the numbers of pages, lists and notes, and the scale and labels of a chart."""

    def __init__(self, src: Path):
        from lxml import etree
        if src.suffix.lower() == ".docx":
            import docx
            d = docx.Document(str(src))
            roots, parts = [d.element.body], [d.part]
        else:
            from pptx import Presentation
            parts = [s.part for s in Presentation(str(src)).slides if s._element.get("show") != "0"]
            roots = [x._element for x in parts]
        rels = [r for p in parts for r in p.rels.values() if not r.is_external]
        rels += [x for r in rels if r.reltype.endswith("/slideLayout") for x in r.target_part.rels.values() if x.reltype.endswith("/slideMaster")]
        xml = {id(r.target_part): (r.reltype, r.target_part) for r in rels if re.search(
            r"/(header|footer|footnotes|endnotes|numbering|chart|diagramData|slideLayout|slideMaster)$", r.reltype)}
        xml = [(kind, etree.fromstring(p.blob)) for kind, p in xml.values()]
        told = [str(x) for _, e in xml for x in e.xpath(
            ".//*[local-name()='t' or local-name()='v']/text() | .//*[local-name()='lvlText']/@* | .//@formatCode")]
        self.again, self.small, deep, note, last = [], 0, 0, 0, ""    # the numbers of notes and lists go up to this
        for p in (p for r in [*roots, *(e for _, e in xml)] for p in r.iter("{*}p")):
            self.small += bool(p.xpath("./*[local-name()='pPr'][*[local-name()='numPr' or local-name()='pStyle' or local-name()='buAutoNum']]"))
            if p.xpath("./*/*[local-name()='pStyle'][starts-with(@*, 'TOC')] | ancestor::*[local-name()='tr'][*/*[local-name()='tblHeader']]"):
                told += p.xpath(".//*[local-name()='t']/text()")
            runs = [[e.xpath("string(@*[local-name()='instr'])"), "".join(e.xpath(".//*[local-name()='t']/text()"))]
                    for e in p.xpath(".//*[local-name()='fld' or local-name()='fldSimple']")]
            for e in p.iter("{*}fldChar", "{*}instrText", "{*}t", "{*}footnoteReference"):
                kind, was = e.xpath("string(@*[local-name()='fldCharType'])"), deep
                deep = max(0, deep + {"begin": 1, "end": -1}.get(kind, 0))
                if deep > was == 0:
                    runs.append(["", ""])
                elif e.tag.endswith("}footnoteReference"):     # its mark stands right behind the figure: "in 2026.1"
                    note += 1
                    if x := re.search(r"\d\S*$", _flat(last)):
                        self.again.append((re.escape(x[0]) + rf"{note}(?!\d)", x[0] + " "))
                elif deep:
                    told.append(e.text)
                    if runs:
                        runs[-1][not e.tag.endswith("}instrText")] += e.text or ""
                last = e.text or "" if e.tag.endswith("}t") else last
            for made, now in runs:
                told.append(now)
                bits = re.findall(r"\d+|[^\W\d_]+|[\W_]", _flat(now).strip())
                if len(bits) > 2 and re.search(r"\d", "".join(bits)) and not made.strip().startswith("="):     # a date is another one on each day, not a sum
                    form = [r"\d{1,2}" if b.isdecimal() and len(b) < 3 else rf"\d{{{len(b)}}}" if b.isdecimal() else r"[^\W\d_]+" if b.isalpha()
                            else r"[^\S\n]+" if b.isspace() else re.escape(b) for b in bits]
                    self.again += [(rf"(?<![\d.,]){''.join(way)}(?![\d.,]?\d)", "".join(bits)) for way in (form, form[::-1])]      # a page from right to left
        told = " ".join(x or "" for x in told)
        self.words, self.figures = _words(told), set(map(_bare, _figures(told)))
        self.drawn = []
        for s in (s for kind, e in xml if kind.endswith("/chart") for s in e.iter("{*}ser")):
            v = [float(x) for x in s.xpath(".//*[local-name()='numCache']//*[local-name()='v']/text()") if re.fullmatch(r"-?[\d.]+(E[+-]?\d+)?", x)]
            self.drawn += [x * k for x in v for k in (1, 100, 1e-3, 1e-6, 1e-9, 100 / (sum(map(abs, v)) or 1))]

    def _scale(self, said: str) -> Counter:
        """The scale of a chart: three figures or more, one after the other, with the same step."""
        row = [(_bare(m[1]), float(m[0].replace(",", "").replace("−", "-"))) for m in re.finditer(r"[-−]?(\d[\d,]*(?:\.\d+)?)", said)] if self.drawn else []
        runs = {j for i in range(len(row) - 2) for a, b, c in [[x for _, x in row[i:i + 3]]] if a != b and abs(a - 2 * b + c) < 1e-6 for j in range(i, i + 3)}
        return Counter(row[j][0] for j in runs)

    def more(self, text: str, said: str, pdf: _Pdf, pages: int) -> bool:
        """Whether the PDF has words or figures that the document, as it is now, doesn't have. Call when `pdf` was asked for all that it has."""
        mine, page = _words(text), _words(said)
        over = {w: n for w, n in (page - mine).items() if w not in self.words and len(w) > 1 and not re.fullmatch("[ivxl]+", w)}
        # what a narrow cell broke in two, or the page ran together, has the letters that the document's other words have
        if sum((Counter({c: k * n for c, k in Counter(w).items()}) for w, n in over.items()), Counter()) - Counter("".join((mine - page).elements())):
            return True
        left = +(pdf.have - self._scale(said))
        for x in dict.fromkeys(pdf.seen):
            if _bare(x) in self.figures or any(_shown(v, [x]) for v in self.drawn) \
                    or all(re.fullmatch(r"[1-9]\d*", b) and int(b) <= self.small + pages for b in x.split(".")):
                left.pop(_bare(x), 0)
        broken = Counter("".join(b for x in _figures(text) if (b := _bare(x)) not in pdf.there))
        return bool(Counter("".join(left.elements())) - broken)


def _same(src: Path, pdf_path: Path) -> bool:
    """Whether all words and figures of `src` could be compared with its PDF and are in it, and the PDF has no others."""
    from meshpool_harness import pdfium_lock as PL
    if src.suffix.lower() in (".md", ".html") or src.stat().st_size > 5_000_000:       # what these print is not worked out here
        return False
    with PL.document(pdf_path) as d:                     # pdfium: pypdf turns the digits of an Arabic page round
        pages = len(d)
        said = "\n".join(d[i].get_textpage().get_text_range() for i in range(pages)) if pages <= 200 else ""
    if src.suffix.lower() in (".xlsx", ".xlsm"):
        return _sheets_same(src, _Pdf(said))
    (text, charts), beside, said = _paper_text(src), _Beside(src), _flat(said).replace("\r\n", "\n")
    text = _GROUPED.sub(lambda m: m[0].replace(" ", ""), _flat(text))
    for form, now in beside.again:
        said = re.sub(form, lambda m, now=now: now, said)
    pdf, less, words = _Pdf(said), _words(text) - _words(said), re.findall(r"[^\W\d_]+", text.casefold())
    run = "".join(words)
    # a word is there by its letters in any order, or run together
    return not any("".join(sorted(w)) in less and run.count(w) > pdf.letters.count(w) for w in words) \
        and all([pdf.has(_bare(x)) for x in _figures(text)]) \
        and all(_shown(v, pdf.seen) for v in charts) and not beside.more(text, said, pdf, pages)


def stale_pdfs(files: list[Path]) -> list[dict]:
    """A PDF next to a document, deck or workbook of the same name that was saved after the PDF was made (QA report: stale
    PDFs passed as checked). Nothing when the PDF has every figure: saving again changes none. Else only that is said, and
    no figure is named: a PDF may be of one sheet, and its text may write a figure another way. [{"doc", "off": [sentence]}]."""
    out = []
    for f in files:
        if f.suffix.lower() != ".pdf" or not f.is_file():
            continue
        for ext in (".docx", ".pptx", ".xlsx", ".xlsm", ".md", ".html"):
            src = f.with_suffix(ext)
            try:
                if not src.is_file() or src.stat().st_mtime <= f.stat().st_mtime + 2:
                    continue
                same = _same(src, f)
            except Exception:  # noqa: BLE001 - a file that can't be read can't be compared
                same = False
            if not same:
                out.append({"doc": f.name, "maybe": True, "off": [f"{src.name} was saved after {f.name} was made. If its figures changed, make the PDF again."]})
            break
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
    charts for empty series. Returns what compare() found, the other findings after it."""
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
        if not r["off"]:                      # a figure the workbook has no cell for may be the sum of two rows: it proves nothing
            CK.passed("figures_match", label, r["checked"], r["doc"])
    return res + extra
