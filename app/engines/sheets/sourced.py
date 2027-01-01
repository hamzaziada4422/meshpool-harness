"""Where a typed figure comes from, as the workbook itself says it: the column headed Source, the row that a link on the cell leads to, the note on
the cell, or one line for the whole block. Used by trace.py.

    source_of(book, "Inputs!B2")  ->  Source(said, file, link, date, at, parts) or None

What only stands beside a figure under another heading is not its source. A figure from the web ages: read more than AGES days before the
workbook's own date it becomes a question, unless it belongs to a period of its own or was read in a document."""
from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass, field
from urllib.parse import unquote

from engines.sheets import words as W
from engines.sheets.graph import Book, Cell
from engines.sheets.trace import _cut, figure, key_of, place

AGES = 90                                 # days after which a figure read on the web is asked about
_FILE = re.compile(r"[^\s|]+\.(?:pdf|docx?|xls[xmb]?|csv|pptx?|txt|msg|eml|png|jpe?g|tiff?)\b", re.I)
_WEB = re.compile(r"https?://[^\s<>\"')]+", re.I)
_DAY = re.compile(r"\b(\d{4})-(\d\d)-(\d\d)\b|\b(\d{1,2})\.? ([^\W\d]{3,})\.?,? (\d{4})\b")


@dataclass
class Source:
    said: str                             # the words that name the source
    at: str                               # the cell they stand in
    how: str = "source"                   # "source", or "note": a note on the cell, which may say something else
    file: str = ""
    link: str = ""                        # an address on the web
    date: _dt.date | None = None          # the day it is of, or was read
    parts: list = field(default_factory=list)          # [(heading, words)] of what stands with it: page, words quoted, day read


def source_of(book: Book, cell) -> Source | None:
    """The source of one cell ("Inputs!B2", or a Cell of the book); None when the workbook gives none."""
    if not isinstance(cell, Cell):
        key = key_of(cell, book.sheets)
        cell = book.cells.get((key[0], *_rc(key[1]))) if key else None
    return _of(book).source(cell) if cell is not None else None


def unlike_its_words(book: Book, x: Cell) -> tuple:
    """(the amount that the words quoted for a typed figure give it, the cell they stand in) when it is another one, else ("", "")."""
    from engines.sheets.cases import _kit
    if not x.typed or not x.num:
        return "", ""
    cell, of = book.wb[x.sheet]._cells.get((x.r, x.c)), _of(book)
    if getattr(cell, "comment", None) is None and getattr(cell, "hyperlink", None) is None and of._column(x) is None or (s := of.source(x)) is None:      # words of its own, not of its table
        return "", ""
    for text in [s.said, *(v for h, v in s.parts if h != "opens")]:
        for words in re.findall(r'"([^"]{8,})"|\u201c([^\u201d]{8,})\u201d', str(text)) or ([(text, "")] if text != s.said else []):
            if said := _kit().unlike_its_words(book.label(x), x.v, words[0] or words[1]):
                return said, s.at
    return "", ""


def told(book: Book, x: Cell, s: Source) -> str:
    """The source of a figure as a line of the trace."""
    return _of(book).said(x, s)


def _of(book: Book) -> "_Sources":
    if not hasattr(book, "_sources"):
        book._sources = _Sources(book)
    return book._sources


def _rc(at: str) -> tuple:
    from openpyxl.utils.cell import coordinate_to_tuple
    return coordinate_to_tuple(at)


def _day(text: str) -> _dt.date | None:
    """The last day a text names: "Nasdaq close, 11 Dec 2026"."""
    out = []
    for y, m, d, d2, month, y2 in _DAY.findall(text):
        try:
            out.append(_dt.date(int(y), int(m), int(d)) if y else _dt.date(int(y2), W._MONTHS[W.norm(month).strip()], int(d2)))
        except (KeyError, ValueError):
            continue
    return max(out, default=None)


def _date(v) -> _dt.date | None:
    return v.date() if isinstance(v, _dt.datetime) else v if isinstance(v, _dt.date) else None


class _Sources:
    def __init__(self, book: Book):
        self.b, self.heads, self._own = book, {}, None
        for x in book.cells.values():
            if x.f is None and isinstance(x.v, str) and len(x.v.strip()) <= 40 and ":" not in x.v and W.names_source(x.v) \
                    and not any(y.num and not W.period(y.v) for y in book.by_sheet[x.sheet][x.r].values()):        # "Tax at source | 120" is a line
                self.heads.setdefault(x.sheet, []).append(x)

    def source(self, x: Cell) -> Source | None:
        y = self._column(x)
        got = self._linked(x) or (self._linked(y) or self._row(y, x) if y is not None else None)
        if got is None and (out := self._leads(x)[1]):
            got = Source(out, x.where, **_place([out]))
        note = self._note(x)
        if got and note:
            got.parts.append(("note on the cell", note.said))
        return got or note or self._line(x)

    # ---- the places a source can stand in
    def _column(self, x: Cell) -> Cell | None:
        """The cell of the Source column in the row of a figure."""
        over = [h for h in self.heads.get(x.sheet, ()) if h.r < x.r]
        row = max((h.r for h in over), default=0)
        if not row or any(row < r < x.r and x.c in hs for r, hs in self.b.head_rows.get(x.sheet, {}).items()):
            return None                                        # another table has begun since
        cells = self.b.by_sheet[x.sheet][x.r]
        for h in sorted((h for h in over if h.r == row), key=lambda h: (h.c < x.c, abs(h.c - x.c))):
            y = cells.get(h.c)
            if y is None or y is x or y.num or isinstance(y.v, bool) or y.v is None:
                continue
            if h.c > x.c:                                      # "Uses | Amount | Sources | Amount": there it names the next amount
                after = next((cells[c] for c in sorted(cells) if c > h.c and cells[c].v is not None), None)
                if after is None or not after.num or after.f is None and not self.b.is_read(after.key):
                    return y
            else:                                              # "Sources | Amount": there it is the name of the row
                before = next((cells[c] for c in sorted(cells, reverse=True) if c < h.c and cells[c].v is not None), None)
                if before is not None and isinstance(before.v, str) and not W.unit(before.v):
                    return y
        return None

    def _linked(self, y: Cell) -> Source | None:
        """The row that a click on a cell leads to in this workbook, or that its formula points at: a line of a sheet of sources."""
        to = key_of(at, self.b.sheets) if (at := self._leads(y)[0]) else None
        z = self.b.cells.get((to[0], *_rc(to[1]))) if to else None
        return self._row(z) if z is not None and z.key[:2] != y.key[:2] else None

    def _leads(self, y: Cell) -> tuple:
        """(a place in this workbook, or a file or an address outside it)."""
        cell = self.b.wb[y.sheet]._cells.get((y.r, y.c))
        h = getattr(cell, "hyperlink", None)
        inside, out = (h.location or "", unquote(h.target or "")) if h is not None else ("", "")
        if y.f and (m := re.match(r'=\s*HYPERLINK\(\s*"([^"]+)"', y.f, re.I)):
            inside, out = (m[1][1:], "") if m[1].startswith("#") else ("", m[1])
        elif y.f and isinstance(y.v, str) and y.link:
            inside = f"{y.link[1]}!{_at(y.link)}"
        if out.startswith("#"):
            inside, out = out[1:], ""
        name = self.b.names.definition(inside, "") if inside and "!" not in inside else None
        return ("" if out else (name or inside).lstrip("="), out)

    def _row(self, first: Cell, x: Cell | None = None) -> Source:
        """What a row says of a source: the cell itself, then with their headings the other cells of a row of sources, or those that stand behind
        the source of the figure x and are no figures of the model."""
        sh, r = first.sheet, first.r
        said = [y for c, y in sorted(self.b.by_sheet[sh][r].items()) if y not in (first, x) and y.c == c and y.v is not None and y.v != ""
                and (x is None or c > first.c or _WEB.match(str(y.v))) and not (y.num and (y.f or y.v != int(y.v) or self.b.is_read(y.key) or (h := self.b.header(sh, r, y.c)) is not None and h.period))]
        texts = [" ".join(str(y.v).split()) for y in (first, *said) if isinstance(y.v, str)]
        parts = [(self._heading(sh, r, y.c), " ".join(y.v.split()) if isinstance(y.v, str) else figure(y.v, y.fmt)) for y in said]
        opens = [o for o in dict.fromkeys(self._leads(y)[1] for y in (first, *said)) if o and not any(o in t for t in texts)]
        days = [d for y in (first, *said) if (d := _date(y.v))]
        return Source(texts[0] if isinstance(first.v, str) else figure(first.v, first.fmt), first.where, date=max(days, default=None) or _day(" | ".join(texts)),
                      parts=parts + [("opens", o) for o in opens], **_place([*texts, *opens]))

    def _heading(self, sh: str, r: int, c: int) -> str:
        head = self.b.header(sh, r, c)
        if head is not None:
            return head.text
        for q, row in self.b.by_sheet[sh].items():             # the first row of a list of words alone
            if q >= r:
                break
            if len(row) >= 2:
                return row[c].v.strip() if c in row and isinstance(row[c].v, str) else ""
        return ""

    def _note(self, x: Cell) -> Source | None:
        note = getattr(self.b.wb[x.sheet]._cells.get((x.r, x.c)), "comment", None)
        text = " ".join(str(getattr(note, "text", "") or "").split())
        if text.startswith("[Threaded comment]"):
            text = text.rpartition("Comment: ")[2]             # what Excel writes before it for older versions
        return Source(text, x.where, "note", date=_day(text), **_place([text])) if text else None

    def _line(self, x: Cell) -> Source | None:
        """"Source: annual report 2026" on a line of its own under the block, or a line under the title that says it once for the sheet."""
        rows, gap = self.b.by_sheet[x.sheet], 0
        for r in range(x.r + 1, x.r + 60):
            row = {id(y): y for y in rows.get(r, {}).values() if y.v is not None}
            y = next(iter(row.values()), None)
            if len(row) == 1 and isinstance(y.v, str) and W.names_source(y.v.partition(":")[0]) and ":" in y.v:
                return Source(" ".join(y.v.partition(":")[2].split()), y.where, date=_day(y.v), **_place([y.v]))
            if (gap or len(row) > 1) and row and not any(z.num or z.f for z in row.values()) or r in self.b.head_rows.get(x.sheet, {}):
                break                                          # the title or the headings of the next table
            gap = gap + 1 if not row else 0
            if gap > 1:
                break
        from engines.sheets.qa import _said_on_top
        if _said_on_top(self.b.wb[x.sheet]):
            y = next((y for r in range(1, 5) if len(row := rows.get(r, {})) == 1 for y in row.values() if isinstance(y.v, str) and len(y.v) >= 30), None)
            return Source(" ".join(y.v.split()), y.where, "note") if y is not None else None
        return None

    # ---- how old it is
    def day(self, since: _dt.date) -> tuple:
        """(the workbook's own date, where it stands). The one date that a sheet gives beside a label and nothing else, when it lies between the
        source and the day the file was saved; else that day."""
        if self._own is None:
            lone = {}
            for sh, rows in self.b.by_sheet.items():
                for row in rows.values():
                    ys = [y for y in row.values() if y.v is not None]
                    if len(ys) == 2 and (d := _date(ys[1].v)) and isinstance(ys[0].v, str):
                        lone.setdefault(d, ys[1].where)
            p = self.b.wb.properties
            self._own = lone, _date(p.modified) or _date(p.created) or _dt.date.today()
        lone, saved = self._own
        if len(lone) == 1 and since <= (d := next(iter(lone))) <= saved:
            return d, f"the date in {lone[d]}"
        return saved, "the day the workbook was saved"

    def said(self, x: Cell, s: Source) -> str:
        """The line of the trace for a source."""
        out = f"{'note on the cell' if s.how == 'note' and s.at == x.where else 'source'}: {_cut(s.said, 300)}"
        out += "".join(f"; {f'{h}: ' if h else ''}{_cut(v, 200)}" for h, v in s.parts)
        if other := unlike_its_words(self.b, x)[0]:
            out += f"; its words say {other}, not {figure(x.v, x.fmt)}"
        if s.at != x.where:
            sh, _, at = s.at.rpartition("!")
            out += f"  ({place(sh, *_rc(at))})"
        if s.date is None or s.how == "note" and not s.link or self._past(x, s):
            return out
        day, whose = self.day(s.date)
        n = (day - s.date).days
        if n >= 0:
            out += f"; {n:,} day{'s' * (n != 1)} before {day:%Y-%m-%d}, {whose}"
            if n > AGES and s.link:
                out += ". It was read on the web that long ago: is it still right?"
        return out

    def _past(self, x: Cell, s: Source) -> bool:
        """A figure of a period of its own, or one read in a document, does not age."""
        lab, _, head = self.b.named(x)
        return bool(W.years(lab)) or head is not None and head.period is not None or bool(_FILE.search(s.link.split("?")[0])) or bool(s.file and not _WEB.search(s.file))


def _at(n) -> str:
    from engines.sheets.graph import letters
    return f"{letters(n[3])}{n[2]}"


def _place(texts: list) -> dict:
    """The file and the address on the web that words name."""
    web = next((m[0].rstrip(".,;") for t in texts if (m := _WEB.search(t))), "")
    plain = [_WEB.sub(" ", t).strip() for t in texts]
    file = next((t for t in plain if len(t) <= 120 and _FILE.search(t) and _FILE.search(t).end() == len(t)), "") or next((m[0] for t in plain if (m := _FILE.search(t))), "")
    return {"file": file, "link": web}
