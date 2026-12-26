"""What the answer, a memo or a slide claims, against what the person's files hold: a part of the one reading (engines/review/together.py).

Whether a sentence speaks of the right row, period, name or unit is meaning, and a model reads it. Code gives it what it needs, and
proves what it says. Until 26 December 2026 82 word patterns guessed the meaning, and 57 of 60 new wrong replies passed them.

    for_reader(job) -> Part        the rows of the files with their cells, where the value of each figure stands, and the question
    holds(problem, job) -> str     the reason in plain words: the cell is there and holds another value than the sentence. An Ask when code
                                   cannot settle it, which reads as a question; False when the files bear the sentence out
    GIVEN                          what the chat rests on (agent/sources.py Sources), or a function that gives it, set by the caller who knows it; else read from the job"""
from __future__ import annotations

import ast
import csv
import io
import itertools
import re
from calendar import monthrange
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

KINDS = ("claim", "cause")                                 # the kinds this part asks for and owns
REPLY = "the reply"
BOOKS = (".xlsx", ".xlsm")
FIGURES, NEAR, LINES = 4200, 3000, 2600                    # characters of the figures, of the rows they stand in or the text names, of the sentences of the files
ALL = 10900                                                # with the rows that are left: a little less than all parts may have together
GIVEN: ContextVar = ContextVar("claims_given", default=None)

ASK = """a sentence of the reply, a memo or a slide gives a figure, a count, a date or a name that is not the one the person's files have for what the sentence speaks of: it stands in another row, another period or another case than the sentence says; its unit or size is another (thousand for million, percent for percentage points); its digits are in another order; or a sum, a difference, a share, a growth rate, an average or a comparison does not come out. Go through every sentence with a figure or a date, in whatever language it is written: find the cells under [rows], or the words of an attached text, that it speaks of, and work it out. [figures] says where code found each value, and [texts] has the sentences of the files that have no cells. Code compared values only: one that stands nowhere may still be right when it can be worked out, and one that stands somewhere may stand in another row than the sentence says. Fields: "quote" the sentence; "figure" the wrong figure, date, name or word as the sentence writes it (for "rose" where it fell, the word and not the figure beside it); "at" the cell that has the right one, as "T1!D4"; "calc" instead of "at" when it has to be worked out, from cells and the numbers of the texts with + - * / ^ ( ) SUM AVERAGE MIN MAX COUNT, such as "(T1!D4-T1!C4)/T1!C4", "SUM(T1!D4:D6)" or "$140 million - $98 million"; when the wrong one is the largest or the smallest, both: "at" the name of the right one and "calc" such as "MAX(T1!D4:D9)"; for a text without cells "against" its exact words and "against_file" its name; "right" the figure as the sentence has to give it, and nothing else. When a figure is taken from the files but belongs to something else there, give the right one; only when the files have no right one for what the sentence speaks of, "at" is "nowhere". That goes for an invented one too, also a small count: "the 43 stores" of a company whose files give no number of stores, however many other figures of the sentence are right. Of two versions of a workbook the newer one counts, unless the sentence speaks of the older. No fault: a figure that is right at the places it is written with, or after a word like "about" or "nearly"; one that the person gave or asked to assume; one that the sentence itself calls an example, a plan or an earlier version; what a step of this turn worked out; a figure from outside that the sentence does not tell as one of the company, the deal or the files, such as a law, a market rate or general knowledge; a year, a number of slides, points or steps of the work itself, or a general remark about a trade. What another question says about charts takes nothing from this one: a figure beside a chart has to come from somewhere too."""
CAUSE = """a sentence gives as a fact why something happened ("because of a gearbox failure"), and no file and no message of the person gives that reason. "quote" the sentence, "figure" the reason as the sentence writes it, "at" "nowhere". No fault: a reason that a file or a message gives, also in other words or in another language; one that the figures of the files show (the profit fell because the costs beside it rose); one that the sentence calls the writer's view, an assumption or a possibility; a general remark that says nothing of this company or this deal."""


@dataclass(eq=False)
class Table:
    """One sheet of a workbook, or a CSV, with its cells by address."""
    id: str                                                # "T1", as the reader names it
    file: str
    sheet: str
    cells: dict                                            # {(row, column): what the cell holds}
    figs: dict = field(default_factory=dict)               # {"D4": figure of the book}
    saved: datetime | None = None                          # when the workbook says it was last saved
    twin: "Table | None" = None                            # the same sheet in another version of the file
    older: bool | None = None                              # than the twin; None when nothing tells

    @property
    def name(self) -> str:
        return self.file + (f", {self.sheet}" if self.sheet else "")


@dataclass
class Given:
    """What the sentences are held against."""
    tables: list = field(default_factory=list)
    texts: list = field(default_factory=list)              # (name, text) of everything without cells, the person's messages first
    whole: bool = True                                     # nothing was cut or could not be read: only then can a figure stand "nowhere"

    @property
    def figs(self) -> list:
        return [f for t in self.tables for f in t.figs.values()]


# ---- the files, once for a reading ------------------------------------------------------------------------------------------------
def rests_on(root, words=(), made=(), hand=(), pages=(), steps=(), skip=(), opened=(), since: float = 0.0, kept=()):
    """The one list of sources (agent/sources.py) with what an answer may rest on besides: the workbooks this chat made, and what the steps
    of the turn gave back. steps: (name, text)."""
    from meshpool_harness.agent import sources as SRC
    out = SRC.listed(root, words, skip, made, pages, hand, opened, since, kept)
    out.items += [(Path(m).name, "", Path(m)) for m in sorted(made) if Path(m).suffix.lower() in BOOKS and Path(m).is_file()][:6]
    out.items += [(name, text[:12000], None) for name, text in steps if text.strip()][-8:]
    return out


def _sources(job):
    """The caller's list, or the one of a chat of which only the job is known: what the sheet says the app made is not the person's."""
    from meshpool_harness.agent import sources as SRC
    if (got := GIVEN.get()) is not None:
        return got() if callable(got) else got
    if not job.root:
        return SRC.Sources([("your messages", job.words, None)])
    root = Path(job.root)
    made = [str((root / f["path"]).resolve()) for f in (job.sheet or {}).get("files") or [] if f.get("path") and not f.get("there")]
    return rests_on(root, [job.words] if job.words else [], made, skip=[f.path for f in job.files])


def given(job) -> Given:
    """The person's files and words, and the workbooks of this job: the answer and the memo rest on those too."""
    if (kept := getattr(job, "claims_given", None)) is not None:
        return kept
    job.claims_given = _gather(_sources(job).without([f.path for f in job.files]), [f.path for f in job.files if f.kind == "model"])
    return job.claims_given


def stands_nowhere(lines: list[dict], src, accounted=()) -> list[dict]:
    """Those of the lines, {"line": text}, with a figure that stands nowhere in these sources and that no simple sum of their figures gives:
    "nowhere" names them, and only them. A row was called missing for its VAT rate, and the person read it of the 48,000 beside it, which was
    in their order book. accounted: the lines of the file that have a source or call themselves an assumption (of that same rate, say)."""
    from engines.sheets import book as B
    from engines.sheets import said as S
    g, known = _gather(src), {round(m.n, 9) for t in accounted for m in S.mentions(t)}
    lost = [(x, [f["text"] for f in B.facts(x["line"], g.figs, g.texts) if not (f["at"] or f["digits"] or f["worked"] or not f["value"] or round(f["value"], 9) in known)]) for x in lines] if g.whole else []
    return [dict(x, nowhere=figs) for x, figs in lost if figs]


def in_cell(src, place: str, col: str, row: str, nums: list) -> str | None:
    """What the cell that a row names as its source says, when it is none of the figures of that row; "" when it is one of them, and None when
    there is no such figure to be read. place: the words around the name of the cell, for the sheet."""
    c, r = 0, int(row)
    for x in col:
        c = 26 * c + ord(x) - 64
    tables = [t for t in _gather(src).tables if isinstance(t.cells.get((r, c)), (int, float)) and not isinstance(t.cells[r, c], bool)]
    tables = [t for t in tables if t.sheet and t.sheet.casefold() in place.casefold()] or tables
    if len(tables) != 1:
        return None
    v = tables[0].cells[r, c]
    if any(_same(s, v * k, True) for s in nums for k in (1, 100, .01, 1e3, 1e-3, 1e6, 1e-6)):
        return ""
    return str(_shown(tables[0], r, c))


def _gather(src, books=()) -> Given:
    out, books = Given(whole=src.whole), list(books)
    for name, text, path in src.items:
        if path is not None and path.suffix.lower() in BOOKS:
            books.append(path)
        elif path is not None and path.suffix.lower() == ".csv":
            _csv(out, path)
        elif text.strip():
            out.texts.append((name, text))
    for p in dict.fromkeys(Path(b) for b in books):
        _workbook(out, p)
    _versions(out)
    return out


def _add(out: Given, file: str, sheet: str, cells: dict, figs: dict, saved=None) -> None:
    if cells:
        out.tables.append(Table(f"T{len(out.tables) + 1}", file, sheet, cells, figs, saved))


def _versions(g: Given) -> None:
    """Two files with the same sheets and the same row names are two versions of one. The numbers and dates in their names tell which is the
    newer, or the time they were saved when it is an hour apart or more. When neither does, code does not guess."""
    def names(t: Table) -> set:
        return {(r, str(v)) for (r, c), v in t.cells.items() if c == 1 and isinstance(v, str)}
    by: dict = {}
    for t in g.tables:
        by.setdefault(t.file, []).append(t)
    files = list(by)
    for i, a in enumerate(files):
        for b in files[i + 1:]:
            pairs = [(x, y) for x in by[a] for y in by[b] if x.sheet == y.sheet and not x.twin and not y.twin and len(names(x) & names(y)) >= .7 * max(len(names(x)), len(names(y)), 1)]
            if not pairs or len(pairs) < .6 * max(len(by[a]), len(by[b])):
                continue
            na, nb = ([int(n) for n in re.findall(r"\d+", Path(f).stem)] for f in (a, b))
            sa, sb = by[a][0].saved, by[b][0].saved
            older = na < nb if len(na) == len(nb) and na != nb and re.sub(r"\d+", "#", a) == re.sub(r"\d+", "#", b) else None if not sa or not sb or abs((sa - sb).total_seconds()) < 3600 else sa < sb
            for x, y in pairs:
                x.twin, y.twin, x.older, y.older = y, x, older, None if older is None else not older
    g.tables.sort(key=lambda t: t.older is True)           # the newer one first
    for i, t in enumerate(g.tables, 1):
        t.id = f"T{i}"


def _in_twin(t: Table, r: int, c: int) -> tuple | None:
    """The cell of the same row and column in the other version."""
    if not t.twin:
        return None
    def key(x: Table, y: int, z: int) -> tuple:
        return str(x.cells.get((y, 1))), next((_shown(x, k, z) for k in range(y - 1, 0, -1) if isinstance(x.cells.get((k, z)), (str, date))), "")
    spots = [(r, c), *(k for k in t.twin.cells if k[1] == c), *(k for k in t.twin.cells if k[1] != c)]
    return next(((t.twin, *k) for k in spots if k in t.twin.cells and key(t.twin, *k) == key(t, r, c)), None)


def _csv(out: Given, path: Path) -> None:
    from engines.sheets import facts as F
    from engines.sheets import said as S
    from meshpool_harness.docread import decode_text
    text = decode_text(path.read_bytes())[:400_000]
    first = text.partition("\n")[0]
    cells = {}
    for r, row in enumerate(csv.reader(io.StringIO(text, newline=""), delimiter=";" if first.count(";") > 1 else ","), 1):
        for c, v in enumerate(row, 1):
            if v.strip():
                cells[r, c] = v.strip() if (n := S.value(v)) is None else n
    _add(out, path.name, "", cells, {f["cell"]: f for f in F._of_text(path.name, text) if f["cell"]})


def _workbook(out: Given, path: Path) -> None:
    from meshpool_harness import xl_open
    from meshpool_harness.agent import sources as SRC
    figs: dict = {}
    for f in SRC.book_figures([path]):
        figs.setdefault(f["sheet"], {})[f["cell"]] = f
    wb = xl_open.open_rows(path, data_only=True)
    try:
        saved = getattr(wb.properties, "modified", None)
        saved = saved.replace(tzinfo=None) if saved else None
        for ws in wb.worksheets:
            cells = {(r, c): v for r, row in enumerate(ws.iter_rows(values_only=True, max_row=2000, max_col=80), 1) for c, v in enumerate(row, 1) if v not in (None, "")}
            mine = figs.get(ws.title, {})
            for a, f in mine.items():                      # a formula whose result nobody saved is worked out by the book
                cells.setdefault(_rc(a), f["value"])
            _add(out, path.name, ws.title, cells, mine, saved)
    finally:
        wb.close()


def _rc(cell: str) -> tuple[int, int]:
    letters = cell.rstrip("0123456789")
    c = 0
    for x in letters:
        c = c * 26 + ord(x) - 64
    return int(cell[len(letters):]), c


def _cell(r: int, c: int) -> str:
    from engines.sheets.book import _col
    return f"{_col(c)}{r}"


# ---- what the reader gets -----------------------------------------------------------------------------------------------------------
def _answers(job) -> list[tuple]:
    """(name, text) of the reply and of each memo and deck with a figure in it."""
    said = [(REPLY, job.reply or "")] + [(f.path.name, "\n".join([t for _, t, _ in f.lines] + [" | ".join(map(str, r)) for _, rows in f.tables for r in rows]))
                                         for f in job.files if f.kind != "model"]
    return [(n, t) for n, t in said if any(c.isdigit() for c in t)] or [(n, t) for n, t in said if job.files and t.strip()]      # "half of the rent" has no digit


def for_reader(job):
    """The part of this lane, or None when the text has no figure or there is nothing to hold it against."""
    from engines.review import together as T
    said = _answers(job)
    if not said:
        return None
    g = given(job)
    if not g.tables and not any(any(c.isdigit() for c in t) for _, t in g.texts):
        return None
    lines, near = figures(said, g)
    words = " ".join(t for _, t in said)
    first, rest = rows(g, near, words)
    room = ALL - sum(map(len, (*lines, *first))) - len(lines) - len(first)
    texts, others = sentences(g, words, _shown_already(job), min(room, LINES))
    room -= sum(len(x) + 1 for x in texts)
    more = []
    for x in rest:                                         # the rest of the tables, as far as there is room
        room -= len(x) + 1
        if room < 0:
            more.append("(rows are left out here)")
            break
        more.append(x)
    room -= sum(len(x) + 1 for x in others) if (fits := sum(len(x) + 1 for x in others) < room) else 0
    job.claims_seen = fits
    facts = ["[figures]", *lines, "", "[rows] row number: column and cell", *first, *(["", "[texts] sentences of the files without cells", *texts] if texts else []),
             *(["", "[rows], the others", *more] if more else []), *(["", "[texts], the others", *others] if others and fits else ["", "(more sentences of the files are left out here)"] if others else [])]
    return T.Part(name="the figures of the answer against the files", asks={"claim": ASK, "cause": CAUSE}, facts="\n".join(facts),
                  texts={REPLY: job.reply} if (job.reply or "").strip() else {}, holds=holds, again=True)


def _shown_already(job) -> set:
    """The names of the files that the reading shows as a whole: those attached to the message."""
    from engines.review import asks as K
    try:
        return {p.name for p in K.attached(job.words, job.root)[:6] if len(K.text_of(p)) <= 6000} if job.words else set()
    except OSError:
        return set()


def figures(said: list, g: Given) -> tuple[list[str], list]:
    """(a line for each figure of the texts, the places the lines name). Code says where a value stands and judges nothing."""
    from engines.sheets import book as B
    lines, near, seen, room = [], [], set(), FIGURES
    for name, text in said:
        if len(said) > 1:
            lines.append(f"of {name}:")
        for f in B.facts(text, g.figs, g.texts):
            told = f["text"].strip()
            if f["kind"] == "num":                         # "43" says nothing without its thing
                told += " (\u2026" + " ".join(text[max(0, f["start"] - 24):f["end"] + 24].split()) + "\u2026)"
            if (name, told) in seen or room < 0:
                continue
            seen.add((name, told))
            at = _newest(f["at"], g)
            near += at + ([p for w in f["worked"] for p in w["of"]] if not at else [])
            how = [f"{w['how']} = {w['shown']} ({'; '.join(_told(p, g) for p in w['of'][:3])})" for w in f["worked"] if w["named"]][:1] if not at else []
            also = [f"the same digits, another size: {_told(p, g)}" for p in _newest(f["digits"], g)[:1]] if not at and not how else []
            lines.append(f"{told}: " + ("; ".join([*(_told(p, g) for p in at[:3]), *(["and more"] if f["more"] or len(at) > 3 else []), *how, *also]) or "")
                         + ("stands nowhere" if not at and not how and not also else ", and stands nowhere else" if also else ""))
            room -= len(lines[-1]) + 1
    return lines, near


def _newest(places: list, g: Given) -> list:
    """The places without those of an older version whose newer one says the same there."""
    here = {(p.get("file"), p.get("sheet"), p.get("cell")) for p in places if p.get("cell")}
    out = []
    for p in places:
        t = _table(g, p.get("file", ""), p.get("sheet", "")) if p.get("cell") else None
        k = _in_twin(t, *_rc(p["cell"])) if t and t.twin and (t.older or t.older is None and t.id > t.twin.id) else None
        if not k or (k[0].file, k[0].sheet, _cell(*k[1:])) not in here:
            out.append(p)
    return out


def _told(p: dict, g: Given) -> str:
    t = _table(g, p.get("file", ""), p.get("sheet", ""))
    if t and p.get("cell"):
        what = ", ".join(x for x in (p.get("row"), p.get("period"), p.get("case")) if x)
        return f"{t.id}!{p['cell']} {what}: {p.get('shown', '')}" + (" (in the older version only)" if t.older else "")
    return f"{p.get('file')}: \u201c{' '.join(str(p.get('line') or '').split())[:120]}\u201d"


def _table(g: Given, file: str, sheet: str) -> Table | None:
    return next((t for t in g.tables if t.file == file and t.sheet == sheet), None)


def _shown(t: Table, r: int, c: int) -> str:
    """A cell as the person sees it, with its unit where the book knows it."""
    from engines.sheets import book as B
    v = t.cells.get((r, c))
    if isinstance(v, (datetime, date)):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return "" if v is None else " ".join(str(v).split())[:80]
    f = t.figs.get(_cell(r, c))
    if f and f["unit"] in ("%", "x", "bps"):
        return B.show(f)
    return f"{v:,.10g}" if f and f["name"] or abs(v) >= 2200 else f"{v:.10g}"      # a year in a header has no name


def rows(g: Given, near: list, words: str) -> tuple[list, list]:
    """The tables with their addresses: (the headers, the rows a figure stands in and those the text names; the other rows). Of an older
    version, the rows that differ from the newer one."""
    from engines.sheets import said as S
    named, spots = S._set(words), {(p.get("file"), p.get("sheet"), _rc(p["cell"])[0]) for p in near if p.get("cell")}
    todo = []                                              # (what goes in first, table, row, the line)
    for t in g.tables:
        by: dict = {}
        for r, c in t.cells:
            by.setdefault(r, []).append(c)
        head = sorted(by)[:next((i for i, r in enumerate(sorted(by)) if any(isinstance(t.cells[r, c], (int, float)) and not 1900 <= t.cells[r, c] <= 2100 for c in by[r])), 3)][:4]
        second = t.twin and (t.older or t.older is None and g.tables.index(t) > g.tables.index(t.twin))
        for r in sorted(by):
            if second and all((k := _in_twin(t, r, c)) and k[0].cells[k[1:]] == t.cells[r, c] for c in by[r]):
                continue
            line = f"{r}: " + " | ".join(f"{_cell(r, c).rstrip('0123456789')} {_shown(t, r, c)}" for c in sorted(by[r])[:24])
            label = S._set(" ".join(str(t.cells[r, c]) for c in by[r] if isinstance(t.cells[r, c], str)))
            rank = 0 if r in head else 1 if (t.file, t.sheet, r) in spots or label and label <= named or second else 2 if label & named else 3
            todo.append((rank, t, r, line))
    room, taken = NEAR, {i for i, x in enumerate(todo) if x[0] == 0}
    used = {id(x[1]) for x in todo if x[0] == 1}
    taken = {i for i in taken if id(todo[i][1]) in used}   # the headers of a table that nothing speaks of come with its rows
    room -= sum(len(todo[i][3]) + 1 for i in taken)
    for i in sorted(range(len(todo)), key=lambda i: todo[i][0]):
        if todo[i][0] in (1, 2) and room - len(todo[i][3]) > 0 and (todo[i][0] == 1 or id(todo[i][1]) in used):
            room -= len(todo[i][3]) + 1
            taken.add(i)
    return _listed(g, [x for i, x in enumerate(todo) if i in taken]), _listed(g, [x for i, x in enumerate(todo) if i not in taken])


def _listed(g: Given, some: list) -> list[str]:
    out, last = [], None
    for _, t, _, line in some:
        if t is not last:
            of = f": an older version of {t.twin.id}, which counts now; only its other rows" if t.older else f": another version of {t.twin.id}; only its other rows" if t.twin and t.older is None and g.tables.index(t) > g.tables.index(t.twin) else ""
            out.append(f"{t.id} = {t.name}{of}")
            last = t
        out.append(line)
    return out


def sentences(g: Given, words: str, shown: set, room: int) -> tuple[list, list]:
    """The sentences of the texts without cells: (those that speak of what the answer speaks of, the others), each in their order. Those that share
    the most words with it come first, and one with a figure or a date before one without. A file in another language shares no words: its
    sentences with a figure come next."""
    from engines.sheets import said as S
    named, todo = S._set(words), []
    for i, (name, text) in enumerate(g.texts):
        if name in shown or not i and len(text) < 2000 and name == "your messages" or Path(name).suffix.lower() in BOOKS:
            continue
        for a, b in S._sentences(text):
            line = " ".join(text[a:b].split())[:300]
            have = {w for w in S._set(line) if not w[:1].isdigit()}
            both = sum(any(w == x or min(len(w), len(x)) > 5 and w[:6] == x[:6] for x in named) for w in have)
            if len(line) > 8 and line != f"# {name}":
                figure = any(c.isdigit() for c in line)
                todo.append((-(both * (2 if figure else 1)) / (4 + len(have)) ** .5 - (.01 if figure else 0), name, line))
    taken = set()
    for i in sorted(range(len(todo)), key=lambda i: todo[i][0]):
        size = len(todo[i][2]) + 4
        if size < room:
            room -= size
            taken.add(i)
    def told(some: list) -> list:
        out, last = [], ""
        for _, name, line in some:
            if "> " + line not in out:
                out += [f"{name}:"] if name != last else []
                last = name
                out.append("> " + line)                    # a sentence of a file, never a note of the app
        return out
    return told([x for i, x in enumerate(todo) if i in taken]), told([x for i, x in enumerate(todo) if i not in taken])


# ---- the proof ------------------------------------------------------------------------------------------------------------------------
class Ask(str):
    """Not a fact but a question to the person: the files speak of it, and code cannot tell which of the two is right."""


def holds(problem: dict, job) -> str | bool:
    """Does the file say something else than the sentence? The reason, with both values, an Ask when code cannot settle it, or False when the
    files bear the sentence out or the objection cannot be followed. A value in the reason was read from a cell or a text, or worked out."""
    from engines.review import together as T
    g, quote = given(job), " ".join(T._line(problem.get("quote")).split())
    figure, right, at, calc, other = (" ".join(T._line(problem.get(k)).split()) for k in ("figure", "right", "at", "calc", "against"))
    if not quote or not figure or not any(f(figure) in f(quote) for f in (str.lower, T._plain)):       # as it stands, or however it is written
        return False
    if problem.get("kind") == "cause":
        return _no_reason(figure, quote, g, job)
    clear = _names_aside(figure, quote, g)
    said = _said(figure, clear)
    if at.lower().strip(". ") == "nowhere":
        return _nowhere(said, quote, other, g, job, clear)
    if said is None and (end := _term(f"{quote} {calc} {other}", figure, right, g, job.lang)) is not None:
        return end
    if said is None and at and (name := _name(at, calc, figure, right, quote, g, job.lang)) is not None:
        return name
    if calc:
        return _calculated(calc, at, said, figure, right, quote, g, job.lang)
    if at:
        return _in_cell(at, said, figure, right, g, job.lang)
    if other:
        return _in_words(other, T._line(problem.get("against_file")), said, figure, right, quote, g, job.lang)
    return False


class Told(Ask):
    """A question for the person alone: nothing goes back to the agent for it."""
    person = True


class Shown(Ask):
    """A question that the agent answers by showing how the figure comes about. The person never reads what it is told to do."""
    todo = "Show the calculation in the text, with the figures of the files it uses, or take the figure out."


def _no_reason(reason: str, quote: str, g: Given, job) -> Told | bool:
    """No file and no message gives this reason: that much code can see. Whether it is right, the person knows."""
    from engines.sheets import said as S
    def like(a: str, b: str) -> bool:
        return a == b or min(len(a), len(b)) > 3 and (a.startswith(b) or b.startswith(a) or len(a) > 5 and a[:6] == b[:6])
    want = {w for w in S._set(reason) if len(w) > 3 and not w[:1].isdigit()}
    lines = [text[a:b] for _, text in g.texts for a, b in S._sentences(text)]
    lines += [" ".join(str(v) for (y, _), v in t.cells.items() if y == r and isinstance(v, str)) for t in g.tables for r in {r for (r, _), v in t.cells.items() if isinstance(v, str)}]
    words = [S._set(x) for x in lines]
    if not want or not g.whole or any(sum(any(like(w, x) for x in have) for w in want) >= .6 * len(want) for have in words):
        return False
    if not getattr(job, "claims_seen", True) and len(S._set(quote) & set().union(*words)) < 2:
        return False                                       # the reader saw only a part of files that may be written in another language
    return Told(_SAY["cause"].get(job.lang, _SAY["cause"]["en"]).format(x=reason))


def _names_aside(figure: str, quote: str, g: Given) -> str:
    """The sentence with the digits masked in which a name of the files ends directly before the figure: "Line 7 957,300" is Line 7 and 957,300."""
    from engines.sheets import said as S
    text, x = S.U.western(quote), S.U.western(figure)
    at = text.lower().find(x.lower())
    head = text[:max(at, 0)].rstrip()
    digits = len(head) - len(head.rstrip("0123456789"))
    if len(text) != len(quote) or not digits:
        return quote
    names = {" ".join(S.U.western(str(v)).lower().split()) for t in g.tables for v in (t.sheet, *t.cells.values()) if isinstance(v, str)}
    low = head.lower()
    if not any(n[-1:].isdigit() and not n.isdigit() and low.endswith(n) and not low[:-len(n)][-1:].isalnum() for n in names):
        return quote
    return quote[:len(head) - digits] + "n" * digits + quote[len(head):]


def _said(figure: str, quote: str):
    """The figure as the book reads it where it stands in the sentence: "12.3" of "$12.3 million" is the whole amount. None for a date or a name."""
    from engines.sheets import said as S
    whole = S.mentions(quote)
    x = S.U.western(figure).lower()
    fits = [s for s in whole if s.text.strip().lower() in x or x in S.U.western(s.text).lower()]
    if fits:
        return fits[0]
    alone = S.mentions(figure)
    return next((s for s in whole for a in alone if s.n == a.n), None) if len(alone) == 1 else None


def _slack(s) -> float:
    """How far a figure may lie from the value it stands for: half of its last place, or of the zeros it ends with."""
    return max(s.half, .505 * s.round_to)


def _unit(t: Table, r: int, c: int) -> str:
    """The unit of a cell as the book has it: its own, or the one that the column, the row, the sheet or a title gives."""
    return (t.figs.get(_cell(r, c)) or {}).get("unit") or ""


def _fig(t: Table, r: int, c: int) -> dict:
    """The cell as a figure of the book, with the unit that counts for it."""
    f = t.figs.get(_cell(r, c)) or {"value": float(t.cells[r, c]), "name": "", "format": ""}
    return dict(f, unit=_unit(t, r, c))


def _same(s, value: float, known: bool, cur: str = "") -> bool:
    """Is the figure of the sentence this value? Without a unit in the file its size and its percent sign are open. cur: the currency of the
    value, when the file gives one; 117,420 dollars are not 117,420 Egyptian pounds."""
    if s.other_money(cur):
        return False
    v = abs(value)
    tries = [(s.value, _slack(s))]
    if s.kind == "%":
        tries.append((s.n, _slack(s) / s.scale))
    if known and s.kind != "num":                          # a bare number is told in the unit of its table
        return any(abs(x - v) <= slack for x, slack in tries)
    return any(abs(x - v * k) <= slack for x, slack in tries + [(s.n, _slack(s) / s.scale)] for k in (1, 1e3, 1e6, 1e9, 1e-3, 1e-6))


def _in_cell(at: str, s, figure: str, right: str, g: Given, lang: str):
    from engines.sheets import said as S
    spot = _ref(at, g)
    if not spot or (spot[1], spot[2]) not in spot[0].cells:
        return False
    t, r, c = spot
    v = t.cells[r, c]
    if isinstance(v, str):                                 # every date of a CSV is text
        v = _date(v) or v
    if isinstance(v, (datetime, date)):
        return _say(lang, _place(t, r, c), _shown(t, r, c), figure) if _other_day(figure, v) else False
    if s is None or isinstance(v, (str, bool)):
        return False
    f = _fig(t, r, c)
    if not _same(s, S.base(f)[1], bool(f["unit"]), S.U.parts(f["unit"])[0]):
        if (k := _in_twin(t, r, c)) and isinstance(k[0].cells[k[1:]], (int, float)) and _same(s, S.base(w := _fig(*k))[1], bool(w["unit"])):
            if t.older:                                    # the sentence has the value that counts now
                return False
            if t.older is None:
                return _ask(lang, _place(t, r, c), f"{_amount(t, r, c)}; {_place(*k)}: {_amount(*k)}", figure)
        return _say(lang, _place(t, r, c), _amount(t, r, c), figure)
    if f["unit"] or s.kind == "num" or abs(s.value - abs(v)) <= _slack(s):
        return False
    size = next((x for x in S.mentions(right) if _same(x, float(v), False)), None)          # the digits agree, and nothing in the file says the size
    return _ask(lang, _place(t, r, c), _shown(t, r, c), figure) if size and abs(size.value - s.value) > max(_slack(s), _slack(size)) else False


def _name(at: str, calc: str, figure: str, right: str, quote: str, g: Given, lang: str):
    """A name against the name in a cell. Which one belongs there is a fact only when the cell stands at the largest or the smallest value the
    reader points to. None: the cell holds no name."""
    from engines.review import together as T
    spot = _ref(at, g)
    v = spot and spot[0].cells.get((spot[1], spot[2]))
    if not isinstance(v, str) or not T._plain(v) or _date(v):
        return None
    t, r, c = spot
    a, b, x = T._plain(v), T._plain(right), T._plain(figure)
    if a in T._plain(quote) or a == x or b and a not in b and b not in a:
        return False
    if m := re.fullmatch(r"\s*(MIN|MAX)\s*\(([^()]*)\)\s*", calc, re.I):
        nums = {k: w for k in _spots(m.group(2), t, g) if isinstance(w := k[0].cells.get(k[1:]), (int, float)) and not isinstance(w, bool)}
        ends = [k for k, w in nums.items() if w == (min if m.group(1).upper() == "MIN" else max)(nums.values())]
        if any(x and x == T._plain(w) for k in ends for w in _labels(*k)):
            return False                                   # the sentence names the right one
        if ends and all(k[0] is t and (k[1] == r or k[2] == c) for k in ends):
            return _say(lang, _place(*ends[0]), f"{v}, {_amount(*ends[0])}", figure)
    return _ask(lang, f"{t.name} {_cell(r, c)}", v, figure)


def _labels(t: Table, r: int, c: int) -> list:
    return [str(v) for (y, x), v in t.cells.items() if isinstance(v, str) and (y == r or x == c)]


def _in_words(other: str, file: str, s, figure: str, right: str, quote: str, g: Given, lang: str):
    from engines.review import together as T
    from engines.sheets import said as S
    home = next((n for n, text in sorted(g.texts, key=lambda x: x[0] != file) if T._there(other, T._plain(text))), "")
    if not home:
        return False
    line = "\u201c" + ", ".join(x for c in other[:200].split("|") if (x := c.strip())) + "\u201d"        # a row of a table without its bars
    if s is None:
        days = [x for x in S.U.dates(other) if x[2] != "name"]
        if S.U.dates(figure):
            if {_date(x[3]) for x in days} & {d for x in S.U.dates(quote) if not T._there(x[3], T._plain(figure)) and (d := _date(x[3]))}:
                return False                               # the sentence gives that date too, for something else than this one
            return _say(lang, home, line, figure) if days and all(_other_day(figure, x[3]) for x in days) else False
        words, other = T._plain(figure), T._plain(other)
        return _ask(lang, home, line, figure) if words not in other and (b := T._plain(right)) and (b in other or not any(c.isdigit() for c in b) and b != words) else False
    there = S.mentions(other)
    if not there:
        return False
    if not any(_same(s, x.value, x.kind != "num", x.cur) for x in there):
        return _say(lang, home, line, figure)
    # the words hold both values, one for another time or case than the other: which one the sentence speaks of, code cannot tell
    return _ask(lang, home, line, figure) if any(_same(r, x.value, x.kind != "num") and not _same(s, r.value, True) for r in S.mentions(right) for x in there) else False


def _calculated(calc: str, at: str, s, figure: str, right: str, quote: str, g: Given, lang: str):
    from engines.sheets import said as S
    wants = S.mentions(right)
    if s is None and (span := _span(quote, wants, lang)):
        return _ask(lang, *span, figure)
    try:
        results, used = _work_out(calc, _ref(at, g) if at else None, g, quote)
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, KeyError, TypeError):
        return False
    where = _all(used) or calc.lstrip("= ")
    single = sorted({k for _, _, ks in used for k in ks}, key=lambda k: (k[0].name, *k[1:]))
    values = ", ".join(_amount(*k) for k in single) if 1 < len(single) <= 4 else ""
    if s is None:                                          # a word: how many, up or down
        counted = re.fullmatch(r"\s*COUNT\s*\(.*\)\s*", calc, re.I)
        have = f"{results[0][0]:,.10g}" if counted else values
        return _ask(lang, where, have, figure) if have else False
    fit = [(v, k) for v, k in results if _fits(s, k)]
    if any(k[0].older for k in single):                    # worked out from an older version: does the newer one bear the sentence out?
        new = _REF.sub(lambda m: ":".join(_newer(m, g)) or m.group(0), calc)
        try:
            fit = [(v, k) for v, k in _work_out(new, None, g, quote)[0] if _fits(s, k) and _same(s, v, k is not None)] or fit
        except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, KeyError, TypeError):
            pass
    if any(_same(s, v, k is not None) for v, k in fit):
        # 1.3 percent and 1.3 percentage points are one number and two things: proven when the difference of two percents is told as a percent
        tail = S.U.western(right).lower().replace(S.U.western(s.text).lower().strip(" %\u066a"), "").strip(" %\u066a")
        points = s.kind == "%" and tail and tail not in S.U.western(quote).lower() and len(single) == 2 and all(_unit(*k) == "%" for k in single) and "-" in calc and "/" not in calc
        return _say(lang, where, right, figure) if points else False
    if wants:                                              # the reader's own figure has to be the one that comes out
        fit = [(v, k) for v, k in fit if any(_same(w, v, k is not None) for w in wants)]
    if not fit:
        if any(_same(s, S.base(_fig(*k))[1], bool(_unit(*k))) for k in single) and values:
            return Ask(_SAY["fits"].get(lang, _SAY["fits"]["en"]).format(place=_all([(k[0], _cell(*k[1:]), [k]) for k in single]), have=values))
        return _ask(lang, where, values, figure) if values else False
    if len({round(v, 9) for v, _ in fit}) > 1:
        return False
    value, kind = fit[0]
    have = _as_written(s, value, kind, single)
    return _say(lang, where, have, figure) if have else _SAY["off"].get(lang, _SAY["off"]["en"]).format(place=where, x=figure)


def _newer(m, g: Given) -> list[str]:
    """The cells of a reference in the newer version of their table; [] when they are no older ones."""
    t = _named(m.group("t"), None, g)
    ends = [_in_twin(t, *_rc(x)) for x in (m.group("a") + m.group("r"), (m.group("b") or "") + (m.group("q") or "")) if x] if t and t.older else []
    return [f"{k[0].id}!{_cell(*k[1:])}" for k in ends] if ends and all(ends) else []


def _fits(s, kind) -> bool:
    """Can a value of this kind be what the figure says? None: no cell gives its unit."""
    return kind is None or kind in {"money": ("money",), "%": ("%", "ratio"), "bps": ("%", "ratio"), "x": ("x", "ratio", "num"), "num": ("num", "ratio", "money", "x")}[s.kind]


def _span(quote: str, wants: list, lang: str) -> tuple[str, str] | None:
    """(two dates of the sentence, the days between them), when the reader's figure is that many."""
    from engines.sheets import units as U
    days = [(d[3], x) for d in U.dates(quote) if (x := _date(d[3]))]
    for i, (a, x) in enumerate(days):
        for b, y in days[i + 1:]:
            if any(w.kind == "num" and w.n == abs((x - y).days) for w in wants):
                return f"{a} \u2013 {b}", _SAY["days"].get(lang, _SAY["days"]["en"]).format(n=abs((x - y).days))
    return None


def _term(words: str, figure: str, right: str, g: Given, lang: str):
    """A date that lies so many days, weeks, months or years after another: both the date and the number stand in one file and are named in the
    objection. Which of the four it is shows in the date the reader gives, so no word is needed. None when this is no such date."""
    from engines.sheets import said as S
    if not S.U.dates(figure) or not S.U.dates(right) or not all(_day(x)[0] and _day(x)[1] for x in (figure, right)):
        return None
    def is_it(d: date, x: str) -> bool:
        whole = _date(x)
        return abs((d - whole).days) <= 1 if whole else (d.year, d.month) == _day(x)[:2]
    def named(text: str) -> tuple:
        return {d: x[3] for x in S.U.dates(text) if (d := _date(x[3]))}, {int(m.n): m for m in S.mentions(S.U.undated(text)) if m.kind == "num" and m.n == int(m.n) and 1 <= m.n <= 600}
    starts, spans = named(words)
    rows = [(t.name, " | ".join(_shown(t, *k) for k in sorted(t.cells) if k[0] == r)) for t in g.tables for r in sorted({r for r, _ in t.cells})] if starts and spans else []
    for name, text in [*g.texts, *rows] if starts and spans else ():
        there, many = named(text)
        for d in starts.keys() & there.keys():
            for n in spans.keys() & many.keys():
                ends = []
                for months, days in ((0, n), (0, 7 * n), (n, 0), (12 * n, 0)):
                    y, m = divmod(d.month - 1 + months, 12)
                    try:
                        ends.append(date(d.year + y, m + 1, min(d.day, monthrange(d.year + y, m + 1)[1])) + timedelta(days))
                    except (ValueError, OverflowError):
                        continue
                if any(is_it(e, figure) for e in ends):
                    return False
                if any(is_it(e, right) for e in ends):
                    return _ask(lang, name, f"{there[d]} + {n} = {right}", figure)
    return None


def _iso(words: str) -> date | None:
    """2026-04-01, the way a table writes a date as text."""
    from engines.sheets import units as U
    t = U.western(words).strip()
    try:
        return date.fromisoformat(t) if len(t) == 10 and t[4::3] == "--" else None
    except ValueError:
        return None


def _date(words: str) -> date | None:
    """A date that gives its day, month and year; None when a part is left out or could be read two ways."""
    if d := _iso(words):
        return d
    y, m, nums = _day(words)
    rest = nums - {y}
    try:
        return date(y, m, rest.pop()) if y and m and len(rest) == 1 else None
    except ValueError:
        return None


def _nowhere(s, quote: str, other: str, g: Given, job, clear: str):
    """The reader finds the figure in no file. Where it does stand, that is the finding: the place shows what it belongs to."""
    from engines.review import together as T
    from engines.sheets import book as B
    from engines.sheets import said as S
    lang = job.lang
    if s is None:                                          # a word is wrong: the figure beside it shows where it comes from
        s = next((x for x in S.mentions(quote) if any(_same(x, y.value, y.kind != "num") for y in S.mentions(other))), None)
    fact = s and next((f for f in B.facts(clear, g.figs, g.texts) if f["start"] <= s.start < f["end"]), None)
    if not fact:
        return False
    if s.counts and (like := [t for t in g.tables if not t.older and sum(1 for r in {r for r, _ in t.cells} if _names_a_row(t, r)) == s.n]):
        # as many as a table has rows: it may be counted from there
        return _ask(lang, "; ".join(t.name for t in like[:2]), ", ".join(str(t.cells[r, 1]) for t in like[:2] for r in sorted({r for r, _ in t.cells}) if _names_a_row(t, r))[:160], s.text.strip())
    if not fact["at"]:
        if not g.whole or any(w["named"] for w in fact["worked"]) or _shown_sum(s, g, job):
            return False
        if spot := _other_money(s, g):
            return _say(lang, *spot, s.text.strip())
        if s.kind in ("%", "x", "bps") or s.kind == "num" and s.places:
            # an IRR, a weighted average, a discount: code tried simple sums only, so it asks for the calculation
            return Shown(_SAY["sum"].get(lang, _SAY["sum"]["en"]).format(x=s.text.strip()))
        return _SAY["nowhere"].get(lang, _SAY["nowhere"]["en"]).format(x=s.text.strip())
    mine = [p for p in fact["at"] if _speaks_of(quote, p)]
    if mine:
        t = _table(g, mine[0].get("file", ""), mine[0].get("sheet", ""))
        if not t or not all((x := _table(g, p.get("file", ""), p.get("sheet", ""))) and x.older for p in mine) or not (k := _in_twin(t, *_rc(mine[0]["cell"]))):
            return False
        return _say(lang, _place(*k), _amount(*k), s.text.strip())        # the value of an older version, and the one that counts now
    at = sorted(fact["at"], key=lambda p: not (p.get("line") and T._plain(other) in T._plain(str(p["line"]))) if other else 0)[:2]
    return _SAY["else"].get(lang, _SAY["else"]["en"]).format(x=s.text.strip(), place="; ".join(_home(p, g) for p in at))


def _other_money(s, g: Given) -> tuple[str, str] | None:
    """(where the same amount stands in another currency, how it stands there): not nowhere, and the finding itself."""
    from engines.sheets import said as S
    if not s.cur:
        return None
    for t in g.tables:
        for a, f in t.figs.items():
            if s.other_money(S.U.parts(f["unit"])[0]) and _same(s, S.base(f)[1], True):
                return _place(t, *_rc(a)), _amount(t, *_rc(a))
    for name, text in g.texts:
        for a, b in S._sentences(text):
            if any(s.other_money(x.cur) and _same(s, x.value, True) for x in S.mentions(text[a:b])):
                return name, "\u201c" + ", ".join(x for c in text[a:b][:200].split("|") if (x := " ".join(c.split()))) + "\u201d"
    return None


def _shown_sum(s, g: Given, job) -> bool:
    """Somewhere in the reply, the memo or the slides stands a calculation that gives the figure, with numbers of the files."""
    from engines.sheets import book as B
    from engines.sheets import said as S
    for _, text in _answers(job):
        for line in S.U.western(text).translate({0xd7: "*", 0xf7: "/", 0x2212: "-"}).splitlines():       # "14.9 \u00d7" alone would be a multiple
            bare = line
            for m in S.mentions(line):                     # "\u00a397.7 million" stands in a calculation as one number
                bare = bare[:m.start] + "0" * (m.end - m.start) + bare[m.end:]
            for m in _SUM.finditer(bare):
                calc = line[m.start():m.end()]
                calc = calc[calc.count(")") < calc.count("(") and calc.startswith("("):]
                try:
                    results, _ = _work_out(calc, None, g, line)
                except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, KeyError, TypeError):
                    continue
                if any(_same(s, v, True) for v, _ in results) and all(f["at"] or f["digits"] or f["value"] == int(f["value"]) and abs(f["value"]) <= 100 for f in B.facts(calc, g.figs, g.texts)):
                    return True
    return False


def _names_a_row(t: Table, r: int) -> bool:
    """A row of the table, not its title or its header: a name, and a figure beside it."""
    return isinstance(t.cells.get((r, 1)), str) and any(isinstance(v, (int, float)) and not isinstance(v, bool) and not 1900 <= v <= 2100 for (y, x), v in t.cells.items() if y == r and x > 1)


def _speaks_of(quote: str, p: dict) -> bool:
    """Does the sentence name the row, and no other period than the one of this place? Then the figure stands where the sentence says."""
    from engines.sheets import said as S
    name = " ".join(str(p.get(k) or "") for k in ("row", "case"))
    if not p.get("cell"):                                  # a line of a text: its words without the figures, but "Tranche 2" is a name
        name = S.U.undated(str(p.get("line") or ""))
        for m in reversed([x for x in S.mentions(name) if x.kind != "num"]):
            name = name[:m.start] + " " + name[m.end:]
    want, have = S._set(name), S._set(quote)
    if not want:                                           # "Total: EGP 117,420": a name of a small word only is a name
        want, have = set(S.toks(name)), set(S.toks(quote))
    told = S.U.periods(quote)
    when = str(p.get("period") or "")
    return bool(want) and want <= have and not (told and when and S.U.period(when) and not any(S.U.same_period(x, S.U.period(when)) for x in told))


def _home(p: dict, g: Given) -> str:
    t = _table(g, p.get("file", ""), p.get("sheet", ""))
    return _place(t, *_rc(p["cell"])) if t and p.get("cell") else f"{p.get('file')}: \u201c{' '.join(str(p.get('line') or '').split())[:160]}\u201d"


# ---- cells and sums -------------------------------------------------------------------------------------------------------------------
_REF = re.compile(r"(?:(?P<t>T\d+)\s*!\s*)?\$?(?P<a>[A-Z]{1,3})\$?(?P<r>\d+)(?:\s*:\s*(?:T\d+\s*!\s*)?\$?(?P<b>[A-Z]{1,3})\$?(?P<q>\d+))?")


def _ref(at: str, g: Given) -> tuple[Table, int, int] | None:
    m = _REF.search(at)
    t = _named(m.group("t") if m else None, None, g)
    return (t, *_rc(m.group("a") + m.group("r"))) if m and t else None


def _named(tid: str | None, last: Table | None, g: Given) -> Table | None:
    if tid:
        return next((t for t in g.tables if t.id == tid), None)
    return last or (g.tables[0] if len(g.tables) == 1 else None)


def _spots(refs: str, last: Table | None, g: Given) -> list:
    """The cells that "T1!B3:B5, C7" names."""
    out: list = []
    for m in _REF.finditer(refs):
        last = _named(m.group("t"), last, g)
        if last is None:
            raise ValueError("no such table")
        r, c = _rc(m.group("a") + m.group("r"))
        q, d = _rc(m.group("b") + m.group("q")) if m.group("b") else (r, c)
        if (q - r + 1) * (d - c + 1) > 5000:
            raise ValueError("too many cells")
        out += [(last, y, x) for y in range(r, q + 1) for x in range(c, d + 1)]
    return out


_MORE = {"SUM": sum, "AVERAGE": lambda x: sum(x) / len(x), "MIN": min, "MAX": max, "COUNT": len}
_SUM = re.compile(r"[(\d][\d()\s]*[-+*/^][-+*/^\d()\s]*[\d)]")          # numbers are masked whole, so a full stop ends it
_PLAIN = {1, 2, 3, 4, 5, 10, 12, 52, 100, 360, 365, 1000, 10000, 1000000}


def _work_out(calc: str, spot, g: Given, quote: str) -> tuple[list, list]:
    """([(the value, its kind)], [(table, the cells as they are named, the cells)]). Kind: money, %, x, num, ratio, None when a cell has no unit.
    A number of a text counts with the size it has there: "260-185" of "$260 million" and "$185 million" are $75 million. Where a number can
    be read two ways there is a value for each. A number that is in no text is refused."""
    from engines.sheets import said as S
    cells, used, last = {}, [], spot[0] if spot else None

    def one(t: Table, r: int, c: int) -> tuple:
        v = t.cells.get((r, c))
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError("no number in " + _cell(r, c))
        f = _fig(t, r, c)
        kind, x, _ = S.base(f)
        return (-abs(x) if v < 0 else x), kind if f["unit"] else None

    def name(m) -> str:
        nonlocal last
        spots = _spots(m.group(0), last, g)
        last = spots[0][0]
        cells[f"v{len(cells)}"] = [one(*k) for k in spots if isinstance(k[0].cells.get(k[1:]), (int, float))] if m.group("b") else one(*spots[0])
        used.append((last, m.group("a") + m.group("r") + (f":{m.group('b')}{m.group('q')}" if m.group("b") else ""), spots))
        return f" v{len(cells) - 1} "
    text = S.U.western(_REF.sub(name, calc)).replace("\u00d7", "*").replace("\u00f7", "/").replace("\u2212", "-").replace("^", "**").lstrip("= ")
    inside = {}
    for s in reversed(S.mentions(text)):                   # "$260 million" and "2%", as somebody writes them in a sum
        if s.kind != "num":
            inside[f"w{len(inside)}"] = s
            text = text[:s.start] + f" w{len(inside) - 1} " + text[s.end:]
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
    told = [(s.n, s.value, s.kind) for t in [quote, *(t for _, t in g.texts)] for s in S.mentions(t)]

    def size(m) -> str:                                    # "54.5*1000000" and "1.25/100": the size is written out, so it counts once
        n, by = float(m.group(1)), float(m.group(3))
        x = n * by if m.group(2) == "*" else n / by
        return repr(x) if any(abs(n - a) < 1e-9 and abs(v - x) <= 1e-9 * max(1, abs(v)) and k != "num" for a, v, k in told) else m.group(0)
    text = re.sub(r"(?<![\w.])(\d+(?:\.\d+)?)\s*([*/])\s*(10+)(?![\w.])", size, text)
    for s in inside.values():
        if not any(abs(s.value - v) <= 1e-9 * max(1, abs(v)) for _, v, _ in told):
            raise ValueError("a number that is in no text")
    tree = ast.parse(text.strip(), mode="eval").body
    reads: dict = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant):
            if not isinstance(n.value, (int, float)) or isinstance(n.value, bool):
                _no()
            x = float(n.value)
            reads[x] = list(dict.fromkeys([(x, "num")] * (x in _PLAIN) + [(v, "%" if k == "bps" else k) for a, v, k in told if abs(a - x) < 1e-9 or abs(v - x) <= 1e-9 * max(1, abs(v))]))
            if not reads[x]:
                raise ValueError("a number that is in no text")

    def go(n, now):
        if isinstance(n, ast.Constant):
            return now[float(n.value)]
        if isinstance(n, ast.Name) and n.id in cells:
            return cells[n.id]
        if isinstance(n, ast.Name) and n.id in inside:
            s = inside[n.id]
            return s.value, "%" if s.kind == "bps" else s.kind
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            v, k = go(n.operand, now)
            return (-v if isinstance(n.op, ast.USub) else v), k
        if isinstance(n, ast.BinOp):
            return _join(n.op, go(n.left, now), go(n.right, now))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id.upper() in _MORE and not n.keywords:
            flat = [x for y in (go(a, now) for a in n.args) for x in (y if isinstance(y, list) else [y])]
            kinds = {k for _, k in flat}
            if not flat or len(kinds) > 1 and n.func.id.upper() != "COUNT":
                _no()
            return float(_MORE[n.func.id.upper()]([v for v, _ in flat])), "num" if n.func.id.upper() == "COUNT" else kinds.pop()
        return _no()
    out = []
    for pick in itertools.islice(itertools.product(*reads.values()), 200):
        try:
            v, k = go(tree, dict(zip(reads, pick)))
        except (ValueError, ZeroDivisionError, OverflowError):
            continue
        if isinstance(v, (int, float)) and v == v and abs(v) != float("inf"):
            out.append((float(v), k) if k != "per hundred" else (v / 100, "ratio"))
    return list(dict.fromkeys(out)) or _no(), used


def _join(op, a: tuple, b: tuple) -> tuple:
    """Two values with their kinds: an amount less an amount is an amount, one over the other is a ratio; an amount and a percentage do not add up."""
    (x, j), (y, k) = a, b
    pure = ("num", "ratio", "x", "%")
    if isinstance(op, (ast.Add, ast.Sub)):
        if j != k and not {j, k} <= {"ratio", "num", "%", "x"} and not {j, k} == {None, "num"}:
            _no()
        kind = j if j == k else None if None in (j, k) else "ratio"
        return (x + y if isinstance(op, ast.Add) else x - y), kind
    if isinstance(op, ast.Mult):
        if (j, k) == ("money", "money"):
            _no()
        hundred = y == 100 and j in ("ratio", "%") or x == 100 and k in ("ratio", "%")
        kind = "per hundred" if hundred else "money" if "money" in (j, k) and None not in (j, k) else None if None in (j, k) else j if j == k and j != "%" else "ratio" if {j, k} & {"ratio", "%", "x"} else "num"
        return x * y, kind
    if isinstance(op, ast.Div):
        if j in pure and k == "money":
            _no()
        return x / y, None if j is None else "ratio" if j == k else None if None in (j, k) else j if j == "money" else "ratio"
    if isinstance(op, ast.Pow) and j in ("ratio", "num", "x", None) and k in ("num", "ratio") and abs(y) <= 60 and x > 0:
        return x ** y, j
    return _no()


def _no():
    raise ValueError("not a plain sum")


# ---- words for the agent and the person -------------------------------------------------------------------------------------------------
_SAY = {
    "not": {"en": "{place}: {have}, not {x}.", "fr": "{place} : {have}, et non {x}.", "ar": "{place}: {have}، وليس {x}.", "es": "{place}: {have}, no {x}.", "de": "{place}: {have}, nicht {x}."},
    "nowhere": {"en": "{x} is in none of the files, and no simple sum of their figures gives it.", "fr": "{x} ne figure dans aucun des fichiers, et aucun calcul simple \u00e0 partir de leurs chiffres ne le donne.",
                "ar": "{x} غير موجود في أي من الملفات، ولا ينتج عن أي حساب بسيط لأرقامها.", "es": "{x} no est\u00e1 en ninguno de los archivos, y ning\u00fan c\u00e1lculo sencillo con sus cifras lo da.",
                "de": "{x} steht in keiner der Dateien, und keine einfache Rechnung mit ihren Zahlen ergibt es."},
    "sum": {"en": "{x} is in none of the files. Which calculation gives it?", "fr": "{x} ne figure dans aucun des fichiers. Quel calcul le donne ?", "ar": "{x} غير موجود في أي من الملفات. ما الحساب الذي يعطيه؟",
            "es": "{x} no est\u00e1 en ninguno de los archivos. \u00bfQu\u00e9 c\u00e1lculo lo da?", "de": "{x} steht in keiner der Dateien. Welche Rechnung ergibt es?"},
    "else": {"en": "In the files, {x} stands for something else: {place}.", "fr": "Dans les fichiers, {x} correspond \u00e0 autre chose : {place}.",
             "ar": "في الملفات، {x} يخص شيئًا آخر: {place}.", "es": "En los archivos, {x} corresponde a otra cosa: {place}.", "de": "In den Dateien steht {x} f\u00fcr etwas anderes: {place}."},
    "off": {"en": "{x} is not what {place} gives.", "fr": "{x} n'est pas ce que donne {place}.", "ar": "{x} ليس ناتج {place}.", "es": "{x} no es lo que da {place}.", "de": "{x} ist nicht das Ergebnis von {place}."},
    "ask": {"en": "Is \u201c{x}\u201d right? {place}: {have}.", "fr": "\u00ab {x} \u00bb est-il juste ? {place} : {have}.", "ar": "هل «{x}» صحيح؟ {place}: {have}.",
            "es": "\u00bfEs correcto \u00ab{x}\u00bb? {place}: {have}.", "de": "Stimmt \u201e{x}\u201c? {place}: {have}."},
    "fits": {"en": "{place}: {have}. Does the sentence fit these figures?", "fr": "{place} : {have}. La phrase correspond-elle \u00e0 ces chiffres ?", "ar": "{place}: {have}. هل تتفق الجملة مع هذه الأرقام؟",
             "es": "{place}: {have}. \u00bfConcuerda la frase con estas cifras?", "de": "{place}: {have}. Passt der Satz zu diesen Zahlen?"},
    "cause": {"en": "No file gives this reason: \u201c{x}\u201d. Is it right?", "fr": "Aucun fichier ne donne cette raison : \u00ab {x} \u00bb. Est-elle juste ?", "ar": "لا يذكر أي ملف هذا السبب: «{x}». هل هو صحيح؟",
              "es": "Ning\u00fan archivo da este motivo: \u00ab{x}\u00bb. \u00bfEs correcto?", "de": "Keine Datei nennt diesen Grund: \u201e{x}\u201c. Stimmt er?"},
    "days": {"en": "{n} days", "fr": "{n} jours", "ar": "{n} يوم", "es": "{n} d\u00edas", "de": "{n} Tage"},
    "check": {"en": "Please check: ", "fr": "\u00c0 v\u00e9rifier : ", "ar": "يرجى التحقق: ", "es": "Por favor, compruebe: ", "de": "Bitte pr\u00fcfen: "},
}


def _say(lang: str, place: str, have: str, figure: str) -> str:
    return _SAY["not"].get(lang, _SAY["not"]["en"]).format(place=place, have=have, x=figure)


def _ask(lang: str, place: str, have: str, figure: str) -> Ask:
    return Ask(_SAY["ask"].get(lang, _SAY["ask"]["en"]).format(place=place, have=have, x=figure))


def _all(used: list) -> str:
    """"Loans.xlsx, Book, C2 and D2": the cells a sum was made of."""
    by: dict = {}
    for t, c, _ in used:
        by.setdefault(t.name, {}).setdefault(c)
    return "; ".join(f"{n} ({', '.join(cs)})" for n, cs in by.items())


def _place(t: Table, r: int, c: int) -> str:
    f = t.figs.get(_cell(r, c)) or {}
    label = f.get("name") or next((str(t.cells[r, x]) for x in range(1, c) if isinstance(t.cells.get((r, x)), str)), "")
    head = f.get("date") or next((_shown(t, y, c) for y in range(r - 1, 0, -1) if isinstance(t.cells.get((y, c)), (str, date))), "")
    what = ", ".join(dict.fromkeys(x for x in (label, f.get("case") or "", head) if x))
    return f"{t.name} {_cell(r, c)}" + (f" ({what})" if what else "")


def _amount(t: Table, r: int, c: int) -> str:
    """The value of a cell with its unit, as the person can compare it with the sentence."""
    from engines.sheets import book as B
    v = t.cells.get((r, c))
    f = _fig(t, r, c) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    return B.show(f, "" if f["unit"] and B.U.size(f["unit"]) == 1 else None) if f and f["unit"] else _shown(t, r, c)


def _as_written(s, value: float, kind, cells: list) -> str:
    """The right value in the shape of the figure it takes the place of: "$2.9 million" for "$3.9 million". "" when what it would say is not
    the value that was worked out, or no other than the figure: then no value is told."""
    from engines.sheets import book as B
    from engines.sheets import said as S
    if kind is None and s.kind in ("money", "num"):                     # no cell says what it is counted in
        return f"{value:,.4g}" if abs(value) < 1000 else f"{value:,.0f}"
    if s.kind == "num" and kind == "money":                # a bare number stands for the unit of its table
        unit = next((u for k in cells if (u := _unit(*k))), "")
        return B.show({"value": value / B.U.size(unit), "unit": unit, "name": "", "format": "0.0"}) if unit else ""
    old = next(iter(re.findall(r"\d[\d.,\u066b\u066c\u00a0\u202f ]*\d|\d", s.text)), "")
    zero = chr(ord(old[0]) - int(old[0])) if old else "0"
    point = "\u066b" if zero != "0" and "." not in old else "," if s.places and old.rfind(",") > old.rfind(".") else "."
    group = next((x for x in "\u00a0\u202f " if x in old), "\u066c" if zero != "0" else "." if point == "," or not s.places and S._POINT.fullmatch(old) and s.n >= 1000 else ",")
    for places in range(s.places, s.places + 4):           # "$0.0 million" says nothing: a place more, until it is the value
        new = f"{abs(value) / s.scale:,.{places}f}".translate({44: group, 46: point} | {48 + i: chr(ord(zero) + i) for i in range(10)})
        have = s.text.replace(old, new).strip()
        back = S.mentions(have)
        if len(back) == 1 and back[0].n and back[0].kind == s.kind and abs(back[0].value - abs(value)) <= max(back[0].half, 1e-12) and abs(back[0].value - s.value) > 1e-12 * max(1, s.value):
            return have
    return ""


def _day(v) -> tuple:
    """(year, month, the numbers) of a date in words or in a cell; 0 where the words do not give it."""
    from engines.sheets import units as U
    if isinstance(v, (datetime, date)):
        return v.year, v.month, {v.day, v.month, v.year, v.year % 100}
    if d := _iso(v):
        return _day(d)
    t = U.western(v).lower()
    nums = {int(x) for x in re.findall(r"\d+", t)}
    year = next((n for n in nums if 1900 <= n <= 2100), 0)
    return year, next((U._MONTHS[w] for w, _, _ in U.cut(t) if w in U._MONTHS), 0), nums


def _other_day(figure: str, v) -> bool:
    """The words give another day, month or year than the file. A part that the words leave out is no difference."""
    y, m, nums = _day(figure)
    fy, fm, have = _day(v)
    return bool(nums) and (bool(y and fy and y != fy) or bool(m and fm and m != fm) or bool(nums - have) and len(have) > 1)


def told(found: list, job=None) -> str:
    """The one line about the answer, for what is still in it after the agent was told: the sentence of the proof, in plain English
    (agent/voice.py says it as the answer speaks)."""
    from dataclasses import replace
    if job is not None and job.lang != "en":
        kept, job = given(job), replace(job, lang="en")
        job.claims_given = kept
        found = [dict(x, told=str(again)) if x.get("told") and x.get("problem") and isinstance(again := holds(x["problem"], job), str) and again else x for x in found]
    points = list(dict.fromkeys(x.get("told") or x.get("why") or x["message"] for x in found))[:4]
    return _SAY["check"]["en"] + " ".join(points) if points else ""
