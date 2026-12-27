"""A long table, read to its last row. The slide maker saw the first 299 rows of a file of 1,000 and nothing said so: every total it
stated was of a part. Here code reads every row, adds it up by each group and by month, and writes that into the brief. The rows
themselves follow when they all fit; else a few, marked as a sample.

    in_brief(path, room) -> the text for the brief, or "" when the file holds no long table
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import re
import sys
from pathlib import Path

LONG = 60                                                   # up to here every row stands in the brief under its column names
MOST = 400_000                                              # rows read of one table
MONTH = r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"   # never the "Mar" of Marketing
_MON = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
_SCALES = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "mln": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9}
_CELL = re.compile(r"(?i)^\(?\s*(?:[A-Z]{3}\s*|[$€£¥﷼]\s*)?([-−+]?)\s*(?:[$€£¥]\s*)?(\d[\d,]*(?:\.\d+)?|\.\d+)\s*(k|thousand|mn|mln|m|million|bn|b|billion)?\s*(%|[A-Z]{3}|[$€£¥﷼])?\s*\)?$")
NOT_ADDED = re.compile(r"(?i)%|percent|\brates?\b|ratio|margin|average|\bavg\b|\bmean\b|median|\bscores?\b|rating|\brank|index|\bgrade|^year$|\byear (?:built|founded|opened)|\bage\b|tenure|"
                       r"satisfaction|\bnps\b|\bper\b(?! (?:month|week|day|year|quarter)\b)|/|\bunit (?:price|cost)|\bprice|\btime\b|multiple|\bcover|dscr|\bltv\b|share|yield|temperature|duration|"
                       r"\bwait|\bid\b|\bno\.?$|code|phone|zip|\bstay\b|درجة|تقييم|سنة|نسبة|متوسط|سعر")


def number(v) -> float | None:
    """1,200 / $1.2m / (500) / 12% / 1.234,50 as a number; None for a date, a code or words."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace("\u00a0", "").replace("\u202f", "")
    if re.fullmatch(r"[^\d]{0,4}\d{1,3}(?:\.\d{3})+,\d+[^\d]{0,4}", s):
        s = s.replace(".", "").replace(",", ".")
    m = _CELL.match(s)
    if not m or re.fullmatch(r"0\d{4,}", s):
        return None
    x = float(m.group(2).replace(",", "")) * _SCALES.get((m.group(3) or "").lower(), 1)
    return -x if m.group(1) in ("-", "−") or s.startswith("(") and s.endswith(")") else x


def day(v) -> dt.date | None:
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    s = str(v or "").strip()
    m = re.match(r"((?:19|20)\d\d)[-/.](\d{1,2})(?:[-/.](\d{1,2}))?(?=$|[ T])", s)
    try:
        if m:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3) or 1))
        m = re.fullmatch(rf"(?i)(?:(\d{{1,2}})[ -])?({MONTH})\.?[ -]((?:19|20)\d\d)", s)
        if m:
            return dt.date(int(m.group(3)), _MON.index(m.group(2)[:3].title()) + 1, int(m.group(1) or 1))
    except ValueError:
        pass
    return None


def _slashed(vals: list[str]) -> list | None:
    """31/12/2026 or 12/31/2026: which one a column writes is told by a day above 12; a column that never tells is left alone."""
    got = [re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-]((?:19|20)\d\d)(?:[ T].*)?", str(v).strip()) for v in vals]
    known = [tuple(map(int, m.groups())) for m in got if m]
    if len(known) < 0.9 * len(vals) or not known:
        return None
    first, second = max(a for a, _, _ in known), max(b for _, b, _ in known)
    if (first > 12) == (second > 12):
        return None
    out = []
    for m in got:
        try:
            a, b, y = map(int, m.groups())
            out.append(dt.date(y, b, a) if first > 12 else dt.date(y, a, b))
        except (AttributeError, ValueError):
            out.append(None)
    return out


def tables_of(p: Path) -> list[tuple[str, list[str], list[list]]]:
    """(name, column names, every row) of each table of a CSV or an Excel file."""
    grids: list[tuple[str, list[list]]] = []
    suffix = p.suffix.lower()
    if suffix in (".csv", ".tsv"):
        from meshpool_harness import csv_shape, docread
        raw = docread.decode_text(p.read_bytes()[:200_000_000])
        csv.field_size_limit(min(sys.maxsize, 2**31 - 1))
        delim = "\t" if suffix == ".tsv" else docread.sniff_delimiter(raw[:200_000])
        grid = []
        for r in csv.reader(io.StringIO(csv_shape.without_sep_line(raw)), delimiter=delim):
            grid.append(r)
            if len(grid) > MOST:
                break
        grids.append((p.name, grid))
    elif suffix in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
        try:
            for ws in wb.worksheets:
                if ws.sheet_state != "visible":
                    continue
                grid = []
                for r in ws.iter_rows(values_only=True):
                    grid.append(list(r))
                    if len(grid) > MOST:
                        break
                grids.append((ws.title, grid))
        finally:
            wb.close()
    out = []
    for name, grid in grids:
        full = lambda r: [c for c in r if c is not None and str(c).strip()]                 # noqa: E731
        wide = max((len(full(r)) for r in grid[:200]), default=0)
        at = next((i for i, r in enumerate(grid[:25]) if len(full(r)) >= max(2, 0.7 * wide)
                   and all(isinstance(c, str) and number(c) is None and day(c) is None for c in full(r))), None)
        if at is None or len(grid) > MOST:
            continue
        head = [str(c or "").strip() for c in grid[at]]
        keep = [j for j, h in enumerate(head) if h]
        rows = [[r[j] if j < len(r) else None for j in keep] for r in grid[at + 1:] if len(full(r)) >= 2]
        head = [" ".join(head[j].replace("|", "/").split()) for j in keep]
        if rows and re.match(r"(?i)\s*(?:grand |sub-?)?totals?\b|الإجمالي|المجموع", str(next((c for c in rows[-1] if c not in (None, "")), ""))):
            rows = rows[:-1]                                # the file's own last line of totals is no row
        if len(set(head)) == len(head) >= 2:
            out.append((name, head, rows))
    return out


def _put(x: float, whole: bool) -> str:
    return f"{x:,.0f}" if whole or abs(x) >= 1000 else f"{x:,.2f}".rstrip("0").rstrip(".")


def _md(head: list[str], rows: list[list]) -> str:
    cell = lambda c: "" if c is None else (c.strftime("%Y-%m-%d") if isinstance(c, (dt.date, dt.datetime)) else f"{c:.10g}" if isinstance(c, float) else " ".join(str(c).replace("|", "/").split()))  # noqa: E731
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(cell(c) for c in r) + " |" for r in rows])


def summed(name: str, head: list[str], rows: list[list], room: int = 20000) -> str:
    """A long table in words and small tables, every figure from all of its rows."""
    n, cols = len(rows), list(zip(*rows))
    said = [[c for c in col if c is not None and str(c).strip()] for col in cols]
    nums, dates, kinds = {}, {}, {}
    for j, h in enumerate(head):
        got = said[j]
        if not got:
            continue
        d = [day(c) for c in cols[j]]
        if sum(x is not None for x in d) < 0.9 * len(got):
            d = _slashed([c for c in cols[j]]) or []
        if d and sum(x is not None for x in d) >= 0.9 * len(got):
            dates[j] = d
            continue
        v = [number(c) for c in cols[j]]
        known = sum(x is not None for x in v)
        distinct = len({str(c).strip() for c in got})
        if known >= 0.9 * len(got) and not re.search(r"(?i)\bid\b|\bcode\b|phone|\bno\.?$|number$|رقم", h) and not (distinct == n and j == 0):
            nums[j] = v
        elif 2 <= distinct <= 40 and distinct <= n / 3:
            kinds[j] = [str(c).strip() if c is not None and str(c).strip() else "(blank)" for c in cols[j]]
    adds = [j for j in nums if not NOT_ADDED.search(head[j])][:5]
    means = [j for j in nums if NOT_ADDED.search(head[j])][:3]
    parts = [f"{name}: {n:,} rows. The tables below are worked out by code from ALL {n:,} rows; take every total, share and count from them."]
    line = []
    for j in [*adds, *means]:
        v = [x for x in nums[j] if x is not None]
        total = f"total {_put(sum(v), True)}, " if j in adds else ""
        gap = f", empty in {n - len(v):,} rows" if len(v) < n else ""
        line.append(f"- {head[j]}: {total}average {_put(sum(v) / len(v), False)}, lowest {_put(min(v), False)}, highest {_put(max(v), False)}{gap}")
    parts.append("\n".join(line))

    def table(title: str, by: list, order: list | None = None):
        groups: dict = {}
        for i, k in enumerate(by):
            if k is not None:
                groups.setdefault(k, []).append(i)
        keys = order or sorted(groups, key=lambda k: -sum(nums[adds[0]][i] or 0 for i in groups[k]) if adds else -len(groups[k]))
        th = [title, "Number of rows", *(head[j] for j in adds), *(f"Average {head[j]}" for j in [*adds[:2], *means])]
        body = []
        for k in keys:
            idx = groups[k]
            row = [k, f"{len(idx):,}"]
            for j in adds:
                row.append(_put(sum(nums[j][i] or 0 for i in idx), all((x or 0) == int(x or 0) for x in nums[j])))
            for j in [*adds[:2], *means]:
                v = [nums[j][i] for i in idx if nums[j][i] is not None]
                row.append(_put(sum(v) / len(v), False) if v else "")
            body.append(row)
        return _md(th, body)
    for j in list(kinds)[:6]:
        parts.append(table(head[j], kinds[j]))
    for j in list(dates)[:1]:
        months = [d and (d.year, d.month) for d in dates[j]]
        if len({m for m in months if m}) <= 36:
            by, order = [m and f"{_MON[m[1] - 1]} {m[0]}" for m in months], [f"{_MON[m - 1]} {y}" for y, m in sorted({m for m in months if m})]
            title = "Month"
        else:
            by, order, title = [m and str(m[0]) for m in months], [str(y) for y in sorted({m[0] for m in months if m})], "Year"
        if len(order) > 1:
            parts.append(table(title, by, order))
    if adds:
        first = sorted((i for i in range(n) if nums[adds[0]][i] is not None), key=lambda i: -nums[adds[0]][i])[:10]
        parts.append(_md([f"Largest rows by {head[adds[0]]}", *head], [[str(k), *rows[i]] for k, i in enumerate(first, 1)]))
    text = "\n\n".join(x for x in parts if x)
    every = _md(head, rows) if n <= 400 else ""
    if every and len(text) + len(every) < room - 200:
        return text + f"\n\nAll {n:,} rows:\n\n" + every
    return text + f"\n\n[a sample of 12 of the {n:,} rows, to show what one looks like; never add these up]\n" + "\n".join(
        " / ".join("" if c is None else str(c)[:40] for c in r) for r in rows[:12])


def in_brief(p: Path, room: int = 20000) -> str:
    got = tables_of(p)
    if not any(len(rows) > LONG for _, _, rows in got):
        return ""
    each = max(4000, room // len(got))
    return "\n\n".join(summed(name, head, rows, each) if len(rows) > LONG else f"## {name}\n\n{_md(head, rows)}" for name, head, rows in got)
