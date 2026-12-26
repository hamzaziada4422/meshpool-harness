"""What a file holds, piece by piece, and what differs between two versions of it: lines, cells, table cells, notes, chart figures,
comments, formats and pictures. Everything the app says about files after a turn (agent/outcome.py) and about the person's own
edits (agent/handmade.py) comes from here. Nothing here reads a request, calls a model or raises."""
from __future__ import annotations

import difflib
import hashlib
import io
import os
import re
import zipfile
from collections import Counter
from typing import NamedTuple

SHEETS, DECKS, DOCS = (".xlsx", ".xlsm"), (".pptx",), (".docx",)
OFFICE = SHEETS + DECKS + DOCS
CAP, OFFICE_CAP = 400_000, 800_000               # a larger file takes seconds to read: it is not compared
_TOKEN = re.compile(r"\s+|\d+(?:[.,]\d+)*%?|[^\W\d_]+|[^\w\s]|_")


class Atom(NamedTuple):
    kind: str                                    # line, cell, notes, chart, comment, format, picture
    name: str                                    # what it is called: the row and column, the series, the words a format is on
    text: str
    at: tuple = ()                               # ("cell", "B2"), ("slide", 3)


class Edit(NamedTuple):
    """One difference between two versions."""
    kind: str
    name: str
    was: str
    now: str
    at: tuple = ()


_ONCE: dict = {}                                 # what was read of the last files, by their bytes: a turn asks several times


def _once(key: tuple, make):
    if key not in _ONCE:
        while len(_ONCE) >= 32:
            _ONCE.pop(next(iter(_ONCE)), None)
        _ONCE[key] = make()
    return _ONCE[key]


def _sha(data: bytes) -> str:
    return hashlib.md5(data, usedforsecurity=False).hexdigest()


def atoms(data: bytes | None, ext: str) -> list[Atom] | None:
    """Everything a person can see in the file, in its order. None when it cannot be read here, or is too large."""
    ext = ext.lower()
    if data is None or len(data) > (OFFICE_CAP if ext in OFFICE else CAP):
        return None

    def read():
        try:
            if ext in OFFICE:
                body = (_sheet if ext in SHEETS else _deck if ext in DECKS else _doc)(io.BytesIO(data))
                return body + _parts(data) if len(body) < 60_000 else None
            return None if b"\0" in data[:4000] else [Atom("line", "", x) for x in data.decode("utf-8").splitlines() if x.strip()]
        except Exception:  # noqa: BLE001 - what cannot be read is not judged
            return None
    return _once(("atoms", _sha(data), ext), read)


def _look(**on) -> str:
    return ", ".join(k if v is True else f"{k} {v}" for k, v in on.items() if v)


def _sheet(f) -> list[Atom]:
    from openpyxl import load_workbook
    out = []
    wb = load_workbook(f)
    for ws in wb.worksheets:
        many = f"{ws.title}!" if len(wb.worksheets) > 1 else ""
        head: dict = {}
        for r in ws.iter_rows():
            row = next((str(c.value) for c in r if isinstance(c.value, str) and not c.value.startswith("=")), "")
            for c in r:
                if c.value is not None:
                    text = str(c.value)
                    if isinstance(c.value, str) and not text.startswith("="):
                        head.setdefault(c.column, text)
                    # a label is known by itself; any other cell by its row and its column
                    name = "" if text == row else " / ".join(dict.fromkeys(x for x in (many.rstrip("!"), row, head.get(c.column, "")) if x and x != text))
                    out.append(Atom("cell", name, text, ("cell", f"{many}{c.coordinate}" + (f" ({row[:40]})" if row and row != text else ""))))
                if c.has_style:
                    rgb = c.fill.fgColor.rgb if c.fill.fill_type else ""
                    ink = c.font.color.rgb if c.font.color is not None and isinstance(c.font.color.rgb, str) else ""
                    look = _look(bold=bool(c.font.b), italic=bool(c.font.i), fill=rgb if isinstance(rgb, str) else "", colour="" if ink.endswith("000000") else ink,
                                 number="" if c.number_format == "General" else c.number_format)
                    if look:
                        out.append(Atom("format", many + (row or c.coordinate), look, ("cell", f"{many}{c.coordinate}")))
    return out


def _deck(f) -> list[Atom]:
    from pptx import Presentation
    out = []

    def frame(t, at, kind="line"):
        for p in t.paragraphs:
            if p.text.strip():
                out.append(Atom(kind, "", p.text, at))
                _runs(p.runs, at, out)

    def walk(shapes, at):
        for s in shapes:
            if getattr(s, "shapes", None) is not None:
                walk(s.shapes, at)
            if s.has_text_frame:
                frame(s.text_frame, at)
            if getattr(s, "has_table", False) and s.has_table:
                _table([[c.text for c in r.cells] for r in s.table.rows], at, out)
            if getattr(s, "has_chart", False) and s.has_chart:
                for plot in s.chart.plots:
                    cats = [str(c) for c in plot.categories]
                    for x in plot.series:
                        out.extend(Atom("chart", f"{x.name}, {cats[i] if i < len(cats) else i + 1}", f"{v:g}", at) for i, v in enumerate(x.values) if v is not None)
    for n, sl in enumerate(Presentation(f).slides, 1):
        walk(sl.shapes, ("slide", n))
        if sl.has_notes_slide and sl.notes_slide.notes_text_frame is not None:
            frame(sl.notes_slide.notes_text_frame, ("notes", n), "notes")
    return out


def _doc(f) -> list[Atom]:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    d, out = Document(f), []

    def walk(box):
        for x in box.iter_inner_content():
            if isinstance(x, Paragraph):
                if x.text.strip():
                    out.append(Atom("line", "", x.text))
                    _runs(x.runs, (), out)
            elif isinstance(x, Table):
                rows = [[c.text for c in r.cells] for r in x.rows]
                _table(rows, (), out)
                for r in x.rows:
                    for c in r.cells:
                        for p in c.paragraphs:
                            _runs(p.runs, (), out)
    walk(d)
    for s in d.sections:
        for box in (s.header, s.footer):
            if not box.is_linked_to_previous:
                walk(box)
    return out


def _table(rows: list, at: tuple, out: list) -> None:
    for r in rows:
        for i, t in enumerate(r):
            if t.strip():
                head = rows[0][i] if i < len(rows[0]) else ""
                out.append(Atom("cell", "" if i == 0 else " / ".join(dict.fromkeys(x for x in (r[0], head) if x.strip() and x != t)), t, at))


def _runs(runs, at: tuple, out: list) -> None:
    for r in runs:
        f = r.font
        size = f"{f.size.pt:g} pt" if f.size else ""
        try:
            ink = str(f.color.rgb or "") if f.color is not None and f.color.type is not None else ""
        except AttributeError:                   # a theme colour
            ink = ""
        look = _look(bold=bool(f.bold), italic=bool(f.italic), underlined=bool(f.underline), size=size, colour=ink, marked=bool(getattr(f, "highlight_color", None)))
        if look and r.text.strip():
            out.append(Atom("format", r.text, look, at))


def _parts(data: bytes) -> list[Atom]:
    """The comments and pictures of an Office file, whatever kind it is."""
    from xml.etree import ElementTree as ET
    out = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for n in sorted(z.namelist()):
            if "/media/" in n:
                out.append(Atom("picture", "", _sha(z.read(n))))
            elif "omment" in n and n.endswith(".xml") and "uthor" not in n:
                for x in ET.fromstring(z.read(n)).iter():
                    if x.tag.rpartition("}")[2] in ("comment", "cm", "threadedComment"):
                        t = "".join(y.text or "" for y in x.iter() if y.tag.rpartition("}")[2] in ("t", "text")).strip()
                        if t:
                            out.append(Atom("comment", "", t))
    return out


def words(data: bytes | None, ext: str) -> list[str] | None:
    """The texts of a file without how they look; None when it cannot be read."""
    got = atoms(data, ext)
    return None if got is None else [a.text for a in got if a.kind not in ("format", "picture")]


# ---------- what differs ---------------------------------------------------------------------------------------------------------
def tokens(t: str) -> list[str]:
    return [x for x in _TOKEN.findall(t[:2000]) if not x.isspace()]


def near(x: str, y: str) -> float:
    return difflib.SequenceMatcher(None, tokens(x), tokens(y), autojunk=False).ratio()


def _ends(a: list, b: list) -> tuple[list, list]:
    """Two lists without what both begin and end with."""
    i = 0
    while i < min(len(a), len(b)) and a[i][:3] == b[i][:3]:
        i += 1
    a, b, k = a[i:], b[i:], 0
    while k < min(len(a), len(b)) and a[-1 - k][:3] == b[-1 - k][:3]:
        k += 1
    return a[:len(a) - k], b[:len(b) - k]


def edits(old: list[Atom] | None, new: list[Atom] | None) -> list[Edit] | None:
    """What was changed, added and taken out between two versions, in the order of the file. None when it cannot be told."""
    if old is None or new is None:
        return None
    a, b = _ends(old, new)
    if len(a) * len(b) > 4_000_000:                  # too much to line up: by counting, so a large file costs no more than reading it
        x, y = Counter(z[:3] for z in a), Counter(z[:3] for z in b)
        return [Edit(k, n, t, "") for k, n, t in x - y] + [Edit(k, n, "", t) for k, n, t in y - x]
    out: list = []
    left: list = [[], []]
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [x[:3] for x in a], [x[:3] for x in b], autojunk=False).get_opcodes():
        if op == "equal":
            continue
        gone, come = a[i1:i2], b[j1:j2]
        for x in list(gone):                     # the same place, or the only line that is like it
            same = [y for y in come if y.kind == x.kind and (y.name == x.name and y.kind != "line" and x.name or len(gone) == len(come) and come.index(y) == gone.index(x))] \
                or ([y for y in come if y.kind == x.kind and near(x.text, y.text) > 0.4] if len(gone) * len(come) < 900 else [])
            if same:
                y = same[0]
                gone.remove(x), come.remove(y)
                if x.text != y.text:
                    out.append(Edit(y.kind, y.name, x.text, y.text, y.at or x.at))
        left[0] += gone
        left[1] += come
    moved = {x[:3] for x in left[0]} & {x[:3] for x in left[1]}          # the same line in another place
    out += [Edit(x.kind, x.name, x.text, "", x.at) for x in left[0] if x[:3] not in moved]
    out += [Edit(x.kind, x.name, "", x.text, x.at) for x in left[1] if x[:3] not in moved]
    return out


def undone(e: Edit, base: list[Atom], person: list[Atom], final: list[Atom]) -> str | None:
    """What stands in the final file in place of the person's edit: "" when it is only gone (or what they took out is back), None when
    the edit is there. A line that was changed further from the person's text has it; one that comes from the old text has not."""
    def count(where, text):
        return sum(x.kind == e.kind and x.text == text and (e.kind == "line" or x.name == e.name) for x in where)
    if not e.now:
        back = count(final, e.was) > count(person, e.was)
        return e.was if back else None
    if count(final, e.now) > count(base, e.now) or count(final, e.now) >= count(person, e.now):
        return None
    if e.kind == "format":
        return None if any(x.kind == "format" and x.text == e.now and near(x.name, e.name) > 0.5 for x in final) else e.was
    if e.kind != "line" and not any(x.kind == e.kind and x.name == e.name for x in final) and any(x.kind == e.kind and x.text == e.now for x in final):
        return None                              # its row has another name now
    like = [x.text for x in final if x.kind == e.kind and (x.name == e.name if e.name and e.kind in ("cell", "chart") else near(x.text, e.now) > 0.4)]
    if not like:
        return ""
    mine, old = set(tokens(e.now)) - set(tokens(e.was)), set(tokens(e.was)) - set(tokens(e.now))
    for y in like:
        has = set(tokens(y))
        if (mine or old) and mine <= has and not (old and old <= has):
            return None
    if e.was and e.was not in like and all(near(y, e.now) >= near(y, e.was) and not (old and old <= set(tokens(y))) for y in like):
        return None                              # changed once more, from what the person had: the list of changes shows it
    return max(like, key=lambda y: near(y, e.was or e.now))


def around(p: str, q: str) -> tuple[str, str]:
    """Two versions of a line, for a person: whole when they are short, else the words that differ with those next to them."""
    p, q = " ".join(p.split()), " ".join(q.split())
    if max(len(p), len(q)) <= 70 or not p or not q:
        return p[:90], q[:90]
    i = len(os.path.commonprefix([p, q]))
    end = min(len(os.path.commonprefix([p[::-1], q[::-1]])), len(p) - i, len(q) - i)
    i = p.rfind(" ", 0, i) + 1
    lead, tail = " ".join(p[:i].split()[-3:]), " ".join(p[len(p) - end:].split(" ")[:4])
    return tuple(f"{lead} {x[i:len(x) - end][:90]}{tail}".strip() for x in (p, q))
