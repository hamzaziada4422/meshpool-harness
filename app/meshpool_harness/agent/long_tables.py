"""The figures of a long table, added up by code: the total of each column, and by each group (a branch, a month, a branch in a month).

A list of sales and a memo with the total of each branch is the most ordinary job there is, and no model adds up 6,000 rows. For the
figure check (agent/honesty.py): a figure found here comes from the person's table. The rows of a long workbook are read here too, with
a time limit; docread shows its first 200."""
from __future__ import annotations

import re
import time
import zipfile
from pathlib import Path

GROUPS, PAIRS = 200, 2000           # a column with more different words than this is no group (an id, a text)
_NUM = re.compile(r"[-+(]?\s*(?:[$£€¥₹]|[A-Z]{3}\s)?\s*[-+]?(\d[\d,.\u00a0\u202f ']*)\s*(?:[$£€¥₹]|[A-Z]{3})?\)?")
_DATE = re.compile(r"(?:(\d{4})[-/.](\d{1,2})[-/.]\d{1,2}|\d{1,2}[-/.](\d{1,2})[-/.](\d{4}))(?:[ T][\d:.]+)?")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٬٫", "01234567890123456789,.")


def number(cell: str, comma: bool = False) -> float | None:
    """What a cell holds, or None. `comma`: the column writes 1.234,50."""
    m = _NUM.fullmatch(cell.strip().translate(_DIGITS))
    if not m:
        return None
    x = re.sub(r"[\u00a0\u202f ']", "", m.group(1))
    x = x.replace(".", "").replace(",", ".") if comma else x.replace(",", "")
    try:
        return -float(x) if cell.strip()[:1] in "-(" or "-" in cell[:m.start(1)] else float(x)
    except ValueError:
        return None


def _tables(text: str):
    """The tables of a text as docread and honesty write them, "a | b | c", each a list of its rows."""
    rows: list[list[str]] = []
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if "|" in line else []
        if cells and all(re.fullmatch(r":?-+:?", c) for c in cells):
            continue
        if not cells or rows and len(cells) != len(rows[0]):
            if len(rows) > 2:
                yield rows
            rows = []
        if cells:
            rows.append(cells)
    if len(rows) > 2:
        yield rows


def totals(text: str, until: float = 0.0) -> list[list[float]]:
    """The total of each column with numbers, whole and by group; the number of rows and the averages of the same; and both once more for
    two groups at once. Apart, because each list is as sure as it is short (holds)."""
    pools: list[list[float]] = [[], [], [], []]
    for rows in _tables(text):
        if until and time.monotonic() > until:
            break
        body = rows[1:]
        cols = list(zip(*body))
        nums, groups = [], []
        for c in cols:
            some = [x for x in c[:200] if x]
            comma = bool(some) and sum(bool(re.search(r"\d,\d{1,2}$", x)) for x in some) * 2 > len(some)
            dates = [_DATE.fullmatch(x) for x in some]
            if some and all(dates):
                got = [_DATE.fullmatch(x) for x in c]
                groups.append([f"{m[1] or m[4]}-{int(m[2] or m[3]):02}" if m else "" for m in got])
                groups.append([m[1] or m[4] if m else "" for m in got])
                continue
            vals = [number(x, comma) for x in c]
            if sum(v is not None for v in vals) * 10 >= len(vals) * 8:
                nums.append(vals)
            if len(set(c)) <= min(GROUPS, len(c) // 2):
                groups.append(list(c))
        whole = [""] * len(body)
        pairs = [list(zip(a, b)) for i, a in enumerate(groups) for b in groups[i + 1:] if len(body) <= 200_000]
        for i, keys in enumerate([whole, *groups, *[p for p in pairs if len(set(p)) <= PAIRS][:6]]):
            sums, others = pools[:2] if i <= len(groups) else pools[2:]
            if until and time.monotonic() > until:
                break
            count: dict = {}
            for k in keys:
                count[k] = count.get(k, 0) + 1
            others += count.values()
            for vals in nums:
                add: dict = {}
                for k, v in zip(keys, vals):
                    if v is not None:
                        add[k] = add.get(k, 0.0) + v
                sums += add.values()
                others += [v / count[k] for k, v in add.items()]
    return pools


def found(n, pools: list[list[float]]) -> bool:
    return n.unit != "%" and any(holds(n, p) for p in pools)


def holds(n, pool: list[float]) -> bool:
    """The figure is one of these, as it is written: "930,699.82", "0.931 million", "930,700". The fewer digits it is written with, the
    more likely that one of many totals lies near it by chance; then it does not count."""
    scale = n.scale or 1.0
    shown = f"{abs(n.value / scale):.{n.decimals}f}"
    digits = shown.replace(".", "").lstrip("0")
    zeros = 0 if n.decimals else len(digits) - len(digits.rstrip("0"))
    for sure, half in ((len(digits), 0.5 * 10 ** -n.decimals), (len(digits) - zeros, 0.5 * 10 ** zeros)):
        if sure >= 3 and 9 * 10 ** (sure - 1) >= 20 * len(pool) and any(abs(abs(v) - abs(n.value)) <= half * scale * 1.0001 + 1e-7 * abs(v) for v in pool):
            return True
    return False


# ---------- the rows of a long workbook ----------------------------------------------------------------------------------------------
_ROW_END, _CELL = b"</row>", re.compile(rb"<c\b([^>]*?)(?:/>|>(.*?)</c>)", re.S)
_V, _T = re.compile(rb"<v[^>]*>([^<]*)</v>"), re.compile(rb"<t\b[^>]*>([^<]*)</t>")


def _plain(raw: bytes) -> str:
    import html
    return html.unescape(raw.decode("utf-8", "replace")).replace("|", "/").replace("\n", " ")


def _dates(z: zipfile.ZipFile) -> set[bytes]:
    """The numbers of the cell formats that show a date."""
    raw = z.read("xl/styles.xml") if "xl/styles.xml" in z.namelist() else b""
    own = {m[1] for m in re.finditer(rb'<numFmt\b[^>]*numFmtId="(\d+)"[^>]*formatCode="([^"]*)"', raw) if re.search(rb"[yY]|d+[^a-z]*m|m+[^a-z]*d", m[2])}
    xfs = re.search(rb"<cellXfs\b.*?</cellXfs>", raw, re.S)
    ids = re.findall(rb'<xf\b[^>]*?numFmtId="(\d+)"', xfs.group(0)) if xfs else []
    return {str(i).encode() for i, x in enumerate(ids) if x in own or 14 <= int(x) <= 22}


def workbook_rows(path: Path, cap: int, until: float) -> tuple[str, bool]:
    """(every sheet as "a | b | c" lines, whether that was all of it), up to `cap` letters or the time `until`."""
    from datetime import date, timedelta
    out, size = [], 0
    with zipfile.ZipFile(path) as z:
        words, dated = [], _dates(z)
        if "xl/sharedStrings.xml" in z.namelist():
            if z.getinfo("xl/sharedStrings.xml").file_size > cap * 20:
                return "", False
            for m in re.finditer(rb"<si\b.*?</si>|<si/>", z.read("xl/sharedStrings.xml"), re.S):
                words.append(_plain(b"".join(_T.findall(m.group()))))
        for name in sorted(n for n in z.namelist() if re.fullmatch(r"xl/worksheets/[^/]+\.xml", n)):
            out.append(f"# {name}")
            with z.open(name) as fh:
                rest = b""
                while block := fh.read(1 << 20):
                    if time.monotonic() > until or size > cap:
                        return "\n".join(out), False
                    rows = (rest + block).split(_ROW_END)
                    rest = rows.pop()
                    for r in rows:
                        cells: list[str] = []
                        for m in _CELL.finditer(r):
                            at = re.search(rb'\br="([A-Z]+)', m[1])
                            i = _column(at[1]) if at else len(cells)
                            v = _V.search(m[2] or b"")
                            text = ""
                            if b't="s"' in m[1] and v:
                                text = words[int(v[1])] if int(v[1]) < len(words) else ""
                            elif b't="inlineStr"' in m[1]:
                                text = _plain(b"".join(_T.findall(m[2] or b"")))
                            elif v:
                                text = _plain(v[1])
                                s = re.search(rb'\bs="(\d+)"', m[1])
                                if s and s[1] in dated and re.fullmatch(r"\d{2,6}(\.\d+)?", text):
                                    text = (date(1899, 12, 30) + timedelta(days=int(float(text)))).isoformat()
                                elif re.fullmatch(r"-?\d+\.\d{9,}(E-?\d+)?", text):
                                    text = repr(round(float(text), 8))           # 0.1 + 0.2, as Excel stores it
                            if i < 500:
                                cells += [""] * (i - len(cells)) + [text]
                        out.append(" | ".join(cells))
                        size += len(out[-1]) + 1
    return "\n".join(out), True


def _column(letters: bytes) -> int:
    n = 0
    for c in letters:
        n = n * 26 + c - 64
    return n - 1
