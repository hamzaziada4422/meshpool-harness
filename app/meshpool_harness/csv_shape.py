"""How a CSV file is written: its separator, its decimal comma, and the columns that are text although they look like
numbers. LibreOffice opened "00123" as 123, a 19-digit account number as 6.22123456789012E+18 and +2010... as a number,
and a file with ";" in one column (hunt X1)."""
from __future__ import annotations

import bisect
import csv
import io
import itertools
import re
from collections import Counter

SEPARATORS = ";\t|,"
_SEP_LINE = re.compile(r"\ufeff?[\"']?sep=(\\t|.)[\"']?[ \t]*(?:\r\n|\r|\n|$)", re.I)
# a leading zero, more digits than a number keeps (15), a + in front, 12E4 (a code, not twelve thousand)
_TEXT = re.compile(r"\s*(?:-?0\d[\d .,-]*|\D?(?:[ -]?\d){16,}|\+\d[\d ()-]{5,}|\d+[eE]\d+)\s*")
_DECIMAL = re.compile(r"\s*-?(?:\d+|\d{1,3}(?:([. ])\d{3})+),(\d+)\s*")
_POINT = re.compile(r"\s*-?(?:\d+|\d{1,3}(?:,\d{3})+)\.(?:\d{1,2}|\d{4,})\s*")


def separator(text: str) -> tuple[str, int]:
    """(separator, lines to leave out): the one a "sep=;" line names (that line is not data), else the one that cuts
    the first rows into the same number of columns; "," when there is none."""
    m = _SEP_LINE.match(text)
    if m:
        return ("\t" if m[1] == "\\t" else m[1]), 1
    best, sep = 0.0, ","
    for d in SEPARATORS:
        try:
            rows = itertools.islice(csv.reader(io.StringIO(text[:200_000], newline=""), delimiter=d), 100)
            widths = [0 if any(c.count('"') % 2 for c in r) else len(r) for r in rows if r]     # cut inside quotes: 0
        except csv.Error:
            continue
        wide = [w for w in widths if w > 1]
        share = max((widths.count(w) for w in set(wide)), default=0) / max(1, len(widths))
        if share > best + 0.01:                          # an even score goes to ";", then tab: "1,5;2,5" has both
            best, sep = share, d
    return sep, 0


def without_sep_line(text: str) -> str:
    return _SEP_LINE.sub("", text, count=1) if _SEP_LINE.match(text) else text


def calc_filter(text: str) -> str:
    """LibreOffice's import filter for this CSV text (already in UTF-8), with its options: separator, first line, the
    text columns and the language whose decimal sign the file uses."""
    sep, skip = separator(text)
    as_text: set = set()
    comma = point = False
    for row in csv.reader(io.StringIO(without_sep_line(text), newline=""), delimiter=sep):
        for i, v in enumerate(row, start=1):
            if i not in as_text and _TEXT.fullmatch(v) and not re.fullmatch(r"\s*-?0+[.,]\d+\s*", v):
                as_text.add(i)
            m = _DECIMAL.fullmatch(v) if "," in v else None
            comma = comma or bool(m and (m[1] or len(m[2]) != 3 or sep == ";"))
            point = point or bool("." in v and _POINT.fullmatch(v))
    language = 1031 if comma and not point else 1033     # German or American: only their decimal signs are used here
    columns = "/".join(f"{i}/2" for i in sorted(as_text))
    return f"Text - txt - csv (StarCalc):{ord(sep)},34,76,{1 + skip},{columns},{language},false,false,false"


def table(text: str, sep: str) -> tuple[list[list[str]], list[str]]:
    """(rows, what to say about them). A quote that is opened and never closed takes every line up to the next quote into
    one cell, so rows disappear without a word: such a line is read as it stands, and named. One that closes where a cell can end
    is one cell, whatever stands in it; when all its lines look like rows of the table, that is said too."""
    rows = list(csv.reader(io.StringIO(text), delimiter=sep))
    said: list = []
    if any("\n" in c or "\r" in c for r in rows for c in r) or text.count('"') % 2:
        rows, broken, either = _with_broken_quotes(text, sep)
        if broken:
            said.append(f"[Note: {_lines(broken)} a quote mark that is never closed. {'Each' if len(broken) > 1 else 'It'} was read as it stands, "
                        "so no row is lost]")
        for first, last in either[:5]:
            said.append(f"[Note: lines {first} to {last} can be read two ways. A quote mark opens in the first and closes in the last, so they are one "
                        "cell here, but each of them also looks like a row of the table]")
    widths = Counter(len(r) for r in rows if len(r) > 1)
    usual, n = max(widths.items(), key=lambda x: x[1], default=(0, 0))
    if n > 2 and n >= 0.8 * sum(widths.values()):
        long = [i for i, r in enumerate(rows, start=1) if len(r) > usual and any(x.strip() for x in r[usual:])]
        if long:
            said.append(f"[Note: {_lines(long, 'row')} more cells than the {usual} columns of the table, probably because of a separator inside a "
                        "value: what stands after it is one column too far to the right]")
    return rows, said


def _lines(ns: list[int], word: str = "line") -> str:
    more = f" and {len(ns) - 10:,} more" if len(ns) > 10 else ""
    return f"{word}{'s' if len(ns) > 1 else ''} {', '.join(map(str, ns[:10]))}{more} {'have' if len(ns) > 1 else 'has'}"


def _with_broken_quotes(text: str, sep: str) -> tuple[list[list[str]], list[int], list[tuple[int, int]]]:
    """The rows of a file with quotes over several lines, each looked at: a real one closes before a separator and leaves the
    row with its columns; a broken one runs to the end, or into another row and gives it other columns. A quote inside a word
    (a 5" pipe) opens nothing. Also: the lines with a broken one, and (first, last) of the cells whose lines could be rows."""
    lines = io.StringIO(text, newline=None).read().split("\n")
    if lines and not lines[-1]:
        lines.pop()

    def read(part: list[str], strict: bool = False) -> list[list[str]]:
        return list(csv.reader([x + "\n" for x in part], delimiter=sep, strict=strict))

    opens = ['"' in x and _inside(x, sep, False) for x in lines]
    whole = Counter(len(r) for r in csv.reader(io.StringIO(text), delimiter=sep) if len(r) > 1).most_common(1)       # not the lines of a letter in one cell
    usual = whole or Counter(len(read([x])[0]) for x, o in zip(lines, opens) if x.strip() and not o).most_common(1)
    usual = usual[0][0] if usual else 0
    spaced = sep == "," and ", " in lines[0]

    def prose(x: str) -> bool:                                    # "Dear Mona, as said, yes": a comma of a sentence has a space after it
        return sep == "," and not spaced and x.count(", ") == x.count(",")
    rows, broken, either, i = [], [], [], 0
    quoted = [n for n, x in enumerate(lines) if '"' in x]         # only these can close a quote
    while i < len(lines):
        got = None
        k = i
        if opens[i]:
            k, still = i, True
            for q in range(bisect.bisect_right(quoted, i), len(quoted)):
                k, still = quoted[q], _inside(lines[quoted[q]], sep, True)
                if not still:
                    break
            try:
                got = None if still else read(lines[i:k + 1], strict=True)
            except csv.Error:
                pass
            if got and len(got[0]) != usual and len(_as_it_stands(lines[i], sep)) == usual:
                got = None
            if got and usual > 2 and k > i and all(len(_as_it_stands(x, sep)) == usual and not prose(x) for x in lines[i:k + 1]):
                either.append((i + 1, k + 1))
        else:
            got = read([lines[i]])
        if got is None:
            broken.append(i + 1)
            got, k = [_as_it_stands(lines[i], sep)], i
        rows += got
        i = k + 1
    return rows, broken, either


def _inside(line: str, sep: str, inside: bool) -> bool:
    """Whether a quote is still open after this line, given whether one was before it."""
    i, start = 0, not inside
    while True:
        if inside:
            j = line.find('"', i)
            if j < 0:
                return True
            double = line[j + 1:j + 2] == '"'
            inside, start, i = double, False, j + 1 + double
        elif start and line[i:i + 1] == '"':
            inside, i = True, i + 1
        else:
            j = line.find(sep, i)
            if j < 0:
                return False
            start, i = True, j + 1


def _as_it_stands(line: str, sep: str) -> list[str]:
    """A line cut at every separator, its stray quote kept; whole quoted cells in it still count as one."""
    cells, k = [], 0
    whole = re.compile(r'"((?:[^"]|"")*)"(?=' + re.escape(sep) + r"|$)")
    while k <= len(line):
        if m := whole.match(line, k):
            cells.append(m[1].replace('""', '"'))
            k = m.end() + 1
            continue
        end = line.find(sep, k)
        end = len(line) if end < 0 else end
        cells.append(line[k:end])
        k = end + 1
    return cells
