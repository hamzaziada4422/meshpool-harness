"""The figures of a long table, added up by code: the total of each column, and by each group (a branch, a month, a quarter, a branch in a
month), any months in a row (a financial year, January to November), the share of a group, and tables of one kind over several files.

A list of sales and a memo with the total of each branch is the most ordinary job there is, and no model adds up 6,000 rows. For the
figure check (agent/honesty.py): a figure found here comes from the person's table. Figures are read here as French, German, Arabic,
Swiss and Indian readers write them, too (readings). The rows of a long workbook are read here too, with
a time limit; docread shows its first 200."""
from __future__ import annotations

import re
import time
import zipfile
from pathlib import Path

GROUPS, PAIRS = 200, 2000           # a column with more different words than this is no group (an id, a text)
_NUM = re.compile(r"[-+(]?\s*(?:[$£€¥₹]|[A-Z]{3}\s)?\s*[-+]?(\d[\d,.\u00a0\u202f ']*)\s*(?:[$£€¥₹]|[A-Z]{3})?\)?")
_DATE = re.compile(r"(?:(\d{4})[-/.](\d{1,2})[-/.]\d{1,2}|(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})|(\d{4})-(\d{2}))(?:[ T][\d:.]+)?")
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


# ---------- one number, as the language of the text writes it ------------------------------------------------------------------------------
_AR = re.compile(r"[٠-٩۰-۹]")
_ODD = re.compile(r"(?<![\d.,])(?:(?P<sure>\d{1,3}(?:[\u00a0\u202f\u2009]\d{3})+(?:[.,]\d+)?|\d{1,3}(?: \d{3})+,\d{1,2}|\d{1,3}(?:\.\d{3})+,\d+|\d{1,3}(?:\.\d{3}){2,}|"
                  r"\d{1,3}(?:['\u2019]\d{3})+(?:\.\d+)?|\d{1,2}(?:,\d{2})+,\d{3}(?:\.\d+)?)|(?P<maybe>\d{1,3}(?: \d{3})+|\d{1,3}[.,]\d{3}|\d+,\d+))(?!\d|[.,]\d)")
_COMMA_MARK = re.compile(r"(?<![\d.,])(?:\d{1,3}(?:[.\u00a0\u202f ]\d{3})+|\d+),\d{1,2}(?![\d,]|\.\d)")
_POINT_MARK = re.compile(r"(?<![\d.,])(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{1,2}(?![\d.]|,\d)|(?<![\d.,])\d{1,3}(?:,\d{3}){2,}(?![\d,])")
_ELSEWHERE = re.compile(r"[À-ÿ\u0600-\u06ff€\u00a0\u202f]|\b(?:und|der|die|les?|des|el|los|del)\b")
_SCALES = [(re.compile(rf"(?<=\d)[ \u00a0\u202f]?(?:{words})(?!\w)"), f" {en} ") for en, words in (
    ("billion", r"milliards?|Milliarden|Mrd\.?|mil millones|مليارات|مليار|Md ?€|Mrd\.? ?€"), ("million", r"millions|Millionen|Mio\.?|millones|millón|ملايين|مليون|M€|Mio\.? ?€"),
    ("thousand", r"mille|Tausend|Tsd\.?|mil|آلاف|ألف|الف|k€|T€"))]


def writes_comma(text: str) -> bool | None:
    """The text writes 1.234,50 (True) or 1,234.50 (False); None: nothing in it tells."""
    head = _western(text[:200_000])
    comma, point = sum(1 for _ in _COMMA_MARK.finditer(head)), sum(1 for _ in _POINT_MARK.finditer(head))
    return None if comma == point else comma > point


def _western(text: str) -> str:
    if text.isascii() or not _AR.search(text):
        return text.replace("٪", "%")
    return re.sub(r"(?<=\d)،(?=\d{3}(?!\d))", ",", text.translate(_DIGITS)).replace("٪", "%")


def plain(text: str, comma: bool | None = False) -> str:
    """The text with every number as 1,234.50, which is all that the reader of numbers (engines/research/library.py) knows."""
    def one(m) -> str:
        x = m.group()
        if m["maybe"]:
            if not comma:
                return x
            return x.replace(".", ",").replace(" ", ",") if re.fullmatch(r"\d{1,3}(?:[. ]\d{3})+", x) else x.replace(",", ".")
        cut = max(x.rfind(","), x.rfind(".")) if re.search(r"[ \u00a0\u202f\u2009'\u2019][^,.]*[,.]\d+$|\.\d{3},\d+$|,\d{3}\.\d+$", x) else len(x)
        return f"{int(re.sub(r'[^0-9]', '', x[:cut])):,}" + (f".{x[cut + 1:]}" if cut < len(x) else "")
    return _ODD.sub(one, _western(text))


def readings(line: str, comma: bool | None) -> list[str]:
    """The ways a line may be meant, the likeliest first: "5,3 Mio. €" is 5.3 million, or 5.3 in a table in millions; "1.234" in a German memo
    without any other figure is 1,234."""
    first = plain(line, comma)
    out = [first]
    for rx, en in _SCALES:
        out[0] = rx.sub(en, out[0])
    if comma is None and _ELSEWHERE.search(line):
        out.append(plain(line, True))
    return list(dict.fromkeys([*out, first]))


def meant(text: str) -> list[str]:
    """The same for the text of a source: as its language writes numbers, as it stands, and both ways when nothing tells."""
    comma = writes_comma(text)
    return list(dict.fromkeys([plain(text, comma), text, *([plain(text, True)] if comma is None and _ELSEWHERE.search(text) else [])]))


# ---------- tables --------------------------------------------------------------------------------------------------------------------------
def _tables(text: str):
    """The tables of a text as docread and honesty write them, "a | b | c", each a list of its rows, all as wide as the widest: Excel
    leaves the empty cells at the end of a row out."""
    rows: list[list[str]] = []
    wide = numbers = 0

    def done():
        if len(rows) > 2:
            yield [r if len(r) == wide else r + [""] * (wide - len(r)) for r in rows]
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if "|" in line else []
        if cells and all(re.fullmatch(r":?-+:?", c) for c in cells):
            continue
        # another table below this one without a line between them: a row of another width in words only, after rows with figures
        if not cells or rows and len(cells) != len(rows[0]) and numbers and sum(bool(c) for c in cells) > 1 and not any(c[:1].isdigit() or number(c) is not None for c in cells):
            yield from done()
            rows, wide, numbers = [], 0, 0
        if cells:
            rows.append(cells)
            wide = max(wide, len(cells))
            numbers = numbers or len(rows) > 1 and any(c[-1:].isdigit() for c in cells)
    yield from done()


class Sums(list):
    """Pools of totals, apart, because each is as sure as it is short (holds). `shares`: the same for percentages."""

    def __init__(self):
        super().__init__([[], [], [], [], [], []])
        self.shares: list[list[float]] = []


def totals(text: str, until: float = 0.0) -> Sums:
    return _add_up(_tables(text), until)


def every(texts: list[tuple[str, str]], until: float = 0.0):
    """The totals of each text, and then those of the tables that stand in several with the same head: twelve files, one for each month."""
    same: dict = {}
    for _, text in texts:
        tables = list(_tables(text))
        yield _add_up(tables, until)
        for rows in tables:
            bodies = same.setdefault(tuple(c.lower() for c in rows[0]), [])
            at = next((i for i, b in enumerate(bodies) if b[:5] == rows[1:6]), None)        # one file read twice, or its first rows
            if at is None:
                bodies.append(rows[1:])
            elif len(bodies[at]) < len(rows) - 1:
                bodies[at] = rows[1:]
    for head, bodies in same.items():
        if len(bodies) > 1 and not (until and time.monotonic() > until):
            yield _add_up([[list(head), *(r for b in bodies for r in b)]], until)


def _months(cells) -> list[int | None] | None:
    """The month of each cell as a running number, when the column holds dates."""
    some = [m for x in cells[:200] if x for m in [_DATE.fullmatch(x)]]
    if not some or not all(some):
        return None
    got = [_DATE.fullmatch(x) for x in cells]
    first = any(m and m[4] and int(m[4]) > 12 for m in got)              # 11/25/2026: the month stands first
    out = []
    for m in got:
        y, mo = (m[1] or m[5] or m[6], m[2] or (m[3] if first else m[4]) or m[7]) if m else (0, 0)
        out.append(int(y) * 12 + int(mo) - 1 if 1 <= int(mo) <= 12 else None)
    return out


def _add_up(tables, until: float) -> Sums:
    """The total of each column with numbers, whole and by group; the number of rows and the averages of the same; both once more for two
    groups at once; and of any months in a row."""
    pools = Sums()

    def late() -> bool:
        return bool(until) and time.monotonic() > until

    def note(got: dict, sums: list, others: list, share: bool = False) -> None:
        """got: {group: [rows, total of each column]}"""
        others += [g[0] for g in got.values()]
        for i in range(1, len(nums) + 1):
            sums += [g[i] for g in got.values()]
            others += [g[i] / g[0] for g in got.values()]
            if len(got) > 1:
                others.append(sum(g[i] for g in got.values()) / len(got))              # "160,000 a month"
            whole = sum(g[i] for g in got.values())
            if share and 1 < len(got) <= 12 and whole:
                pools.shares.append([g[i] / whole * 100 for g in got.values()])

    def by(keys) -> dict:
        got: dict = {}
        for at, k in enumerate(keys):
            g = got.get(k)
            if g is None:
                g = got[k] = [0] + [0.0] * len(nums)
            g[0] += 1
            for i, vals in enumerate(nums, 1):
                g[i] += vals[at] or 0.0
        return got

    def rolled(got: dict, to) -> dict:
        out: dict = {}
        for k, g in got.items():
            o = out.setdefault(to(k), [0] * len(g))
            for i, v in enumerate(g):
                o[i] += v
        return out

    for rows in tables:
        if late():
            break
        body = rows[1:]
        nums, groups, dates = [], [], []
        for c in zip(*body):
            months = _months(c)
            if months:
                dates.append(months)
                continue
            some = [x for x in c[:200] if x]
            comma = bool(some) and sum(bool(re.search(r"\d,\d{1,2}$", x)) for x in some) * 2 > len(some)
            vals = [number(x, comma) for x in c]
            filled = sum(bool(x) for x in c)
            if filled > 1 and sum(v is not None for v in vals) * 10 >= filled * 8:
                nums.append(vals)
            if len(set(c)) <= min(GROUPS, len(c) // 2):
                groups.append(list(c))
        note(by([""] * len(body)), pools[0], pools[5])
        for g in groups:
            if not late():
                note(by(g), pools[0], pools[1], True)
        for months in dates[:3]:
            for at, g in enumerate([None, *groups]):
                if late() or g and len(body) > 200_000:
                    break
                got = {k: v for k, v in by(list(zip(months, g or [""] * len(body)))).items() if k[0] is not None}
                if len(got) > PAIRS:
                    continue
                sums, others = pools[2:4] if g else pools[:2]
                note(got, sums, others)
                for n in (3, 6, 12):
                    note(rolled(got, lambda k, n=n: (k[0] // n, k[1])), sums, others)
                each: dict = {}
                for (m, k), v in got.items():
                    each.setdefault(k, {})[m] = v
                if len(each) <= 50:
                    for mine in each.values():               # months in a row: January to November, a financial year from April
                        line = sorted(mine)[-36:]
                        for a in range(len(line)):
                            run = [0.0] * len(nums)
                            for m in line[a:]:
                                run = [x + y for x, y in zip(run, mine[m][1:])]
                                pools[4] += run
        for i, a in enumerate(groups[:4]):
            for b in groups[i + 1:4]:
                if not late() and len(body) <= 200_000 and len(got := by(list(zip(a, b)))) <= PAIRS:
                    note(got, pools[2], pools[3])
    return pools


def found(n, pools: Sums) -> bool:
    return any(holds(n, p) for p in (pools.shares if n.unit == "%" else pools))


def holds(n, pool: list[float]) -> bool:
    """The figure is one of these, as it is written: "930,699.82", "0.931 million", "930,700". The fewer digits it is written with, the
    more likely that one of many totals lies near it by chance; then it does not count."""
    scale = n.scale or 1.0
    shown = f"{abs(n.value / scale):.{n.decimals}f}"
    digits = shown.replace(".", "").lstrip("0")
    zeros = 0 if n.decimals else len(digits) - len(digits.rstrip("0"))
    v = abs(n.value)
    for sure, half in [(len(digits), 0.5 * 10 ** -n.decimals * scale)] + ([(len(digits) - zeros, 0.5 * 10 ** zeros * scale)] if zeros else []):
        if sure < 3 or 9 * 10 ** (sure - 1) < 20 * len(pool) or not any(abs(abs(x) - v) <= half * 1.0001 + 1e-7 * abs(x) for x in pool):
            continue
        near = sum(abs(abs(x) - v) <= 0.1 * v for x in pool)  # the averages of a branch in a month lie so close that any average is one of them
        if near * half <= (0.012 if n.unit == "%" else 0.004) * v:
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
                rest, row = b"", 0
                while block := fh.read(1 << 20):
                    if time.monotonic() > until or size > cap:
                        return "\n".join(out), False
                    rows = (rest + block).split(_ROW_END)
                    rest = rows.pop()
                    for r in rows:
                        no = re.search(rb'<row\b[^>]*?\br="(\d+)"', r)
                        if no and int(no[1]) > row + 1:
                            out.append("")                   # an empty row: another table may begin
                        row = int(no[1]) if no else row + 1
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
