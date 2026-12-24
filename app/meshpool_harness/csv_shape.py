"""How a CSV file is written: its separator, its decimal comma, and the columns that are text although they look like
numbers. LibreOffice opened "00123" as 123, a 19-digit account number as 6.22123456789012E+18 and +2010... as a number,
and a file with ";" in one column (hunt X1)."""
from __future__ import annotations

import csv
import io
import itertools
import re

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
