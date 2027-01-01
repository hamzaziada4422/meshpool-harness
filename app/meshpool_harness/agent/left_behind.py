"""A figure changed in one file of the chat and left as it was in the others.

"Use 9% instead", after a model, a deck and a memo were made: the model was changed, the reply said "done", and the deck
and the memo still said 8%. This reads the files only. A figure counts as changed when the same cell, or the same line
of a document, held another number before this turn, and the old number is nowhere in that file any more. The same means the
same words, or the same row and column heads: where a row or a year came in between, nothing is said. A file is left behind when this chat made it, this turn did not write it, and it shows the old number and not the new one."""
from __future__ import annotations

import os
import re
import tempfile
from bisect import bisect_left
from pathlib import Path

from meshpool_harness import figures_match as FM
from meshpool_harness.core.swallowed import swallowed

EXT = (".xlsx", ".xlsm", ".docx", ".pptx")
_BOOK = (".xlsx", ".xlsm")
_FIGURE = re.compile(r"(?<![\w.,])\d[\d,.\u00a0\u202f]*\d(?:\s?%)?|(?<![\w.,])\d(?:\s?%)?")
_WORD = re.compile(r"[^\W\d_]")
_AFTER, _BEFORE = re.compile(r"[^\W\d_]*"), re.compile(r"(?:[$€£¥]|\b[A-Z]{3})\s?$")
_SIGN = {"$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY"}
_DECIMAL = re.compile(r"[-+(\u2212]?\d+\.\d+\)?")
MANY = 12                                     # more figures than this is new data, not a changed assumption


def _read(m, text: str):
    """(as written, value, half of its last digit, unit) of one match of _FIGURE, or None. A bare whole number is a count,
    and a bare 14.30 or 4.12 may be a time, a date or a clause: neither is read."""
    raw = m.group().strip()
    num, pct = raw.rstrip("% \u00a0\u202f"), raw.endswith("%")
    num = re.sub(r"[\u00a0\u202f]", "", num)
    unit = "%" if pct else (_AFTER.match(text, m.end()).group() or (_BEFORE.search(text[max(0, m.start() - 6):m.start()]) or [""])[0].strip())
    unit = _SIGN.get(unit, unit)
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", num):
        num = num.replace(",", "")
    elif re.fullmatch(r"\d+,\d+", num):
        num = num.replace(",", ".")               # 8,5 % on a French page
    elif not pct:
        return None
    if not re.fullmatch(r"\d+(\.\d+)?", num):
        return None
    by = 100 if pct else 1
    return raw, float(num) / by, 0.5 * 10 ** -len(num.partition(".")[2]) / by, unit


def _long(v: float) -> bool:
    """Three figures or more: seldom the same number by chance."""
    return len(f"{abs(v):.10f}".rstrip("0").replace(".", "").lstrip("0")) > 2


def _shown(text: str) -> list:
    """What _read gives for each percentage and amount in a text."""
    return [x for m in _FIGURE.finditer(text or "") for x in [_read(m, text)] if x]


def _is(shown: tuple, v: float) -> bool:
    return abs(shown[1] - v) <= shown[2] * 1.0001


def _cells(path, typed: dict | None = None) -> dict:
    from engines.forge.own_layout import raw_cells
    return {k: float(v) for k, v in (raw_cells(path) if typed is None else typed).items() if isinstance(v, (int, float)) and not isinstance(v, bool)}


def _figures(path) -> list:
    if Path(path).suffix.lower() in _BOOK:            # a cell is compared as it is, not as it is shown
        return [(f"{v * 100:g}%" if abs(v) < 1 else f"{v:,.10g}", v, 1e-9, None) for v in _cells(path).values()]
    return _shown(FM.text_of(Path(path)))


def _head(words, v: float):
    """The words beside a cell, without the cell's own figure: "Discount rate (8%)" beside 0.08 is the same row at 9%."""
    if not isinstance(words, str):
        return words
    return _FIGURE.sub(lambda m: "#" if (f := _read(m, words)) and _is(f, v) else m.group(), words)


def _heads(path) -> dict:
    """{cell: (its figure, the words left of it, the words above it)} of a workbook"""
    from openpyxl.utils.cell import coordinate_to_tuple

    from engines.forge.own_layout import raw_cells
    typed = raw_cells(path)
    figures, out, above, left, row = _cells(path, typed), {}, {}, None, None
    for (sheet, at), v in typed.items():                   # row by row: the last words met in each column, and in this row
        r, c = coordinate_to_tuple(at)
        if (sheet, r) != row:
            row, left = (sheet, r), None
        mine = (sheet, at) in figures
        if mine:
            out[(sheet, at)] = (figures[(sheet, at)], left, above.get((sheet, c)))
        if not mine and not str(v).startswith("=") or v in range(1900, 2101):
            left = above[(sheet, c)] = v
    return out


def _places(path) -> dict:
    """{where it stands: [the figures of each line there]} of a document. A line is known by its words, a cell of a table by the
    words left of it and above it too, a point of a chart by its series and category. Bare figures are nowhere."""
    out: dict = {}

    def put(text, *where):
        for line in text.splitlines():
            if got := _shown(line):
                words = _FIGURE.sub(lambda m: "#" if _read(m, line) else m.group(), line).strip()
                if _WORD.search(" ".join((*where, words))):
                    out.setdefault((*where, words), []).append(got)

    def figure(x):
        return _shown(x) or _DECIMAL.fullmatch(x.strip())

    def table(t):
        above: dict = {}
        for row in t.rows:
            cells = [c.text for c in row.cells]
            for i, text in enumerate(cells):
                put(text, next((x for x in cells[:i] if x.strip() and not figure(x)), ""), above.get(i, ""))
                if text.strip() and not figure(text):
                    above[i] = text
    if Path(path).suffix.lower() == ".docx":
        import docx
        d = docx.Document(str(path))
        put("\n".join(p.text for p in d.paragraphs))
        for t in d.tables:
            table(t)
        return out
    from pptx import Presentation
    for sh in (sh for slide in Presentation(str(path)).slides for sh in slide.shapes):
        if sh.has_text_frame:
            put(sh.text_frame.text)
        elif getattr(sh, "has_table", False) and sh.has_table:
            table(sh.table)
        elif getattr(sh, "has_chart", False) and sh.has_chart:
            for plot in sh.chart.plots:
                for s, name, v in ((s, c, v) for s in FM.shown_series(plot) for c, v in zip(plot.categories, FM.series_values(s)) if v is not None and abs(v) >= 1000):
                    out.setdefault((s.name, str(name)), []).append([(f"{v:,.10g}", v, 1e-9, "")])
    return out


def _among(v: float, values: list) -> bool:
    """Whether a value is in a sorted list: only the two beside its place can be it."""
    i = bisect_left(values, v)
    return any(abs(x - v) < 1e-9 for x in values[max(0, i - 1):i + 1])


def _changes(before, after) -> list:
    """(old figure, new figure) as _read gives them, for each one that is another now, the old one gone from the whole file.
    Only pairs that are certain: a wrong one would tell the writer to put a wrong figure into the other files."""
    pairs = []
    if Path(after).suffix.lower() in _BOOK:
        was, now = _heads(before), _heads(after)
        here = sorted(v for v, _beside, _above in now.values())
        for k, (v, left, above) in was.items():
            new, beside, over = now.get(k) or (v, None, None)
            # a small whole number (a year count, a row number) says nothing about another file
            if new != v and above == over and (left or above) and (v != int(v) or abs(v) >= 1000) and _head(left, v) == _head(beside, new):
                pairs.append(((f"{v:,.10g}", v, 1e-9, None), (f"{new:,.10g}", new, 1e-9, None)))
    else:
        was, now = _places(before), _places(after)
        here = sorted(f[1] for f in _figures(after))
        old = {round(f[1], 9) for lines in was.values() for line in lines for f in line}
        for where, lines in now.items():
            first = was.get(where) or []
            if [len(x) for x in first] != [len(x) for x in lines]:
                continue                                   # one more or one less: which is which?
            alone = len(lines) == 1 and len(lines[0]) == 1
            pairs += [(a, b) for x, y in zip(first, lines) for a, b in zip(x, y)
                      if a[1] != b[1] and a[3] == b[3] and (alone or round(b[1], 9) not in old)]     # "from 5 to 6" may have moved on
    to: dict = {}
    for a, b in pairs:
        to.setdefault(round(a[1], 9), set()).add(round(b[1], 9))
    pairs = list({(a[1], a[3]): (a, b) for a, b in pairs if len(to[round(a[1], 9)]) == 1
                  and not _among(a[1], here)}.values())
    return pairs if len(pairs) <= MANY else []


def changed(before, after) -> list:
    """(old, new) for each figure that _changes is certain of."""
    return [(a[1], b[1]) for a, b in _changes(before, after)]


def _same(f: tuple, old: tuple) -> bool:
    """Whether a figure of another file is the old one: its value and its unit, and not a short number that is there by chance."""
    if f[3] == old[3]:
        return _is(f, old[1]) and (f[3] != "" or _long(f[1]))
    return _is(f, old[1]) and not (f[3] and old[3]) and ("%" in (f[3], old[3]) or _long(f[1]))


def _others(root, cp, wrote: set) -> list:
    """The office files this chat made and this turn did not write."""
    out = []
    for at, dirs, files in os.walk(str(root)):
        dirs[:] = [] if at[len(str(root)):].count(os.sep) > 2 else [d for d in dirs if not d.startswith(".") and d != "node_modules"]
        out += [Path(at) / f for f in files if f.lower().endswith(EXT) and not f.startswith(("~$", "."))]
        if len(out) > 60:
            break
    return [p for p in sorted(out) if str(p.resolve()) not in wrote and cp.was(p) == b""]


def find(root, cp) -> list:
    """{"file", "shows", "new", "in"} for each file left behind. Nothing where the chat's own record of its files is off."""
    from meshpool_harness.xl_keep import before_turn
    written = [Path(root) / r for r in (cp.turn_written() if cp is not None else None) or [] if str(r).lower().endswith(EXT)]
    pairs = []
    with tempfile.TemporaryDirectory(prefix="mh-before-") as tmp:
        for i, p in enumerate(written[:8]):
            data = before_turn(cp, p) if p.is_file() else None
            if not data:
                continue
            old = Path(tmp) / f"{i}{p.suffix}"
            old.write_bytes(data)
            try:
                pairs += [(a, b, p.name) for a, b in _changes(old, p)]
            except Exception as e:  # noqa: BLE001 - a file that does not open is told by its own check
                swallowed(e, "left_behind.changed")
    out = []
    for p in _others(root, cp, {str(w.resolve()) for w in written}) if pairs else []:
        try:
            has = _figures(p)
        except Exception as e:  # noqa: BLE001
            swallowed(e, "left_behind.figures")
            continue
        for a, b, where in pairs:
            hit = next((f for f in has if _same(f, a) and not _is(f, b[1])), None)
            if hit and not any(_is(f, b[1]) for f in has):    # both figures: a table of cases
                new = f"{b[1] * 100:.10g}%" if hit[0].endswith("%") > b[0].endswith("%") else b[0]
                out.append({"file": p.name, "shows": hit[0], "new": new, "in": where})
                break
    return out


def told(reply: str, item: dict) -> bool:
    """The reply names the file and the old figure in one sentence."""
    stem = Path(item["file"]).stem.lower()
    return any(stem in s.lower() and any(f[0].replace(" ", "") == item["shows"].replace(" ", "") for f in _shown(s))
               for s in re.split(r"(?<=[.!?])\s+|\n", reply or ""))
