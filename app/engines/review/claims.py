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
import os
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
        for a, f in figs.items():                          # every word to the left of the figure, not only the one that the book takes as the name
            r, c = _rc(a)
            f["row"] = [x for k in range(1, c) if isinstance(x := cells.get((r, k)), str) and len(x) <= 60 and x not in (f.get("name"), f.get("case")) and not _date(x)]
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
    figs = {f["cell"]: f for f in F._of_text(path.name, text) if f["cell"]}
    for f in figs.values():                                # "revenue_egp": the head of the column gives the unit, as in a workbook
        *_, last = str(f.get("case") or "").replace("_", " ").rpartition(" ")
        f["unit"] = f.get("unit") or S.U.label_unit(str(f.get("case") or "").replace("_", " "))[1] or (money[0] if (money := S.U.currency(last))[2] else "")
    _add(out, path.name, "", cells, figs)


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
    said = [(n, _even(t)) for n, t in said]
    return [(n, t) for n, t in said if any(c.isdigit() for c in t)] or [(n, t) for n, t in said if job.files and t.strip()]      # "half of the rent" has no digit


def for_reader(job):
    """The part of this lane, or None when the text has no figure or there is nothing to hold it against."""
    from engines.review import together as T
    said = _answers(job) if os.environ.get("MH_CLAIMS", "1") != "0" else []       # the switch of every check of what a reply claims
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


# ---- the proof behind an objection --------------------------------------------------------------------------------------------------
class Ask(str):
    """Neither proven nor refuted: the sentence for the person. reader: what the agent gets with it, the reader's own reason and the values code
    has read for it. read: whether it has read any."""
    reader = ""
    read = False


def holds(problem: dict, job) -> str | bool:
    """One of three. The files contradict the sentence at the very place it speaks of: that place and its value, as a str. They bear it out there:
    False. Anything else is an Ask, which the agent looks at once. How the reader filled in the form decides nothing, nor does its label."""
    from meshpool_harness.agent import voice
    got, why = _proof(problem, job)
    if got:
        figure = _numbers(_text(problem, "figure"))
        if voice.said_no(figure, set() if isinstance(got, Ask) else _numbers(got) - figure):
            got, why = False, "the person has said no to it"
    log = getattr(job, "claims_log", None)
    if log is None:
        log = job.claims_log = []
    log.append((str(problem.get("label") or problem.get("kind") or ""), "dropped" if not got else "open" if isinstance(got, Ask) else "shown", why))
    return got


def _plain_ids(text: str, g: Given) -> str:
    """"T1!C5" is a name between code and the reader; everybody else reads the file and the sheet."""
    return re.sub(r"\b(T\d+)\s*!", lambda m: f"{t.name}, " if (t := _named(m.group(1), None, g)) else m.group(0), text)


def answered(x: dict, before: str, after: str, job) -> bool:
    """An open point is over when the agent keeps its figure with a reason from the files: the answer has a new sentence, about that figure or beside
    it, that names a file, or gives a figure at the place it stands for, or a calculation that comes out."""
    from engines.sheets import said as S
    if not isinstance(x.get("told"), Ask):
        return False
    g, old = given(job), " ".join(_even(before).split())
    quote, figure = _text(x["problem"], "quote") or _even(x.get("said") or ""), _text(x["problem"], "figure")
    for line in _even(after).splitlines():
        for a, b in S._sentences(line):
            new = " ".join(line[a:b].split())
            if not new or new in old or not (figure and figure in new or quote and quote in " ".join(line.split())):
                continue
            if any(t.file.rpartition(".")[0].lower() in new.lower() for t in g.tables) or any(n.rpartition(".")[0].lower() in new.lower() for n, _ in g.texts if "." in n):
                return True
            for s in S.mentions(new):
                if Line(new, new, s, s.text, g).borne_out() or _shown_sum(s, g, type("J", (), {"reply": new, "files": []})()):
                    return True
    return False


def _numbers(text: str) -> set:
    from engines.sheets import said as S
    return {round(m.n, 9) for m in S.mentions(str(text))}


def _text(problem: dict, key: str) -> str:
    from engines.review import together as T
    return _even(" ".join(T._line(problem.get(key)).split()))


def _even(text: str) -> str:
    """With a comma for the Arabic thousands mark. The figure book leaves that mark out, and every place behind it moves by one: labels were cut in the
    wrong place, and a currency lost its last letter."""
    return text.replace("\u066c", ",")


def _proof(problem: dict, job) -> tuple:
    from engines.review import together as T
    from engines.sheets import said as S
    g, lang = given(job), job.lang
    quote, figure, right, at, calc, other = (_text(problem, k) for k in ("quote", "figure", "right", "at", "calc", "against"))
    if not quote and figure:                               # the field is empty: the one sentence that has the figure
        has = [t[a:b].strip() for _, t in _answers(job) for a, b in S._sentences(t) if figure in t[a:b]]
        quote = has[0] if len(has) == 1 else ""
    if not quote:
        return False, "no sentence of the text is named"
    stands = bool(figure) and any(f(figure) in f(quote) for f in (str.lower, T._plain))
    clear = _names_aside(figure, quote, g) if stands else quote
    s, days = _said(figure, clear) if stands else None, [x[3] for x in S.U.dates(figure)] if stands else []
    word = stands and s is None and not days and not any(set(S.toks(figure)) <= set(S.toks(m.text)) for m in S.mentions(clear))      # "rose", a name: code does not read what a word says
    if s is None and not word:                             # an empty or an odd field, or a year: the figure is in the sentence
        kinds = {m.kind for m in S.mentions(right)}
        own = [m for m in S.mentions(clear) if not kinds or m.kind in kinds]
        s = own[0] if len(own) == 1 and all(not _day(d)[1] for d in days) else None
    x = figure if stands else s.text.strip() if s else ""
    line = Line(quote, clear, s, x, g)

    def ask(why: str, *read) -> tuple:
        stand = [_place(t, *_rc(a)) if isinstance(t, Table) else t for t, a in itertools.islice(line.equal(), 3)] if s and not days and not word else []
        parts = [*(p for p in read if p), f"In the files {x} stands at: {'; '.join(dict.fromkeys(stand))}." if stand else f"{x} is in none of the files as it is written." if s and not days and g.whole else "",
                 "The reader says: " + "; ".join(p.rstrip(". ") for p in (_text(problem, "fix"), f"right is {right}" if right else "", f"against it: {other}" if other else "", f"calculation: {calc}" if calc else "") if p) + "." if right or other or calc or problem.get("fix") else ""]
        out = Ask(_say(lang, "open"))
        out.reader, out.read = _plain_ids(" ".join(p for p in parts if p), g), any(read)
        return out, why
    if problem.get("kind") == "cause" and not calc and not _ref(at, g):
        want = {w for w in S._set(figure) if len(w) > 3 and not w[:1].isdigit()}
        rows = [" ".join(str(v) for (y, _), v in t.cells.items() if y == r and isinstance(v, str)) for t in g.tables for r in {r for r, _ in t.cells}]
        if want and any(S._cover(want, S._set(z)) >= .6 for z in [*rows, *(t[a:b] for _, t in g.texts for a, b in S._sentences(t))]):
            return False, "a file gives the reason"
        return ask("no line of the files gives the reason")
    # "it did not rise to 17.6%, it fell to 17.6%": what is wrong is not the figure, and code does not read the rest
    mends = right or _text(problem, "fix")
    kept = s is not None and any(m.kind == s.kind and _same(s, m.value, True, m.cur) for m in S.mentions(mends)) and bool(S._set(mends) - S._set(s.text) - S._set(quote))
    word = word or kept and not calc
    # 1. borne out at the place the sentence itself speaks of, or by the calculation it shows
    if s and not word and not kept and (place := line.borne_out(bool(days), _ref(at, g))):
        return False, "it stands there: " + place
    if days and (place := line.date_stands(days[0])):
        return False, "it stands there: " + place
    if s and not days and not word and not kept and _shown_sum(s, g, job):
        return False, "the calculation beside it gives it"
    if days and (term := line.term(f"{quote} {calc} {other}", days[0], right)):
        home, sum_, end, own = term
        if not _other_day(days[0], end):
            return False, "the term ends then"
        if own and _agrees_on_day(line, right, end):
            return _say(lang, "not", place=f"{home}: {sum_}", have=right, x=x), "the term of the sentence ends on another day"
        return ask("a term that the sentence does not name", f"{home}: {sum_} = {right}.")
    # 2. what the reader points to
    if calc:
        return _by_sum(line, calc, at, right, word or bool(days), ask, lang)
    if at and (spot := _ref(at, g)) and (spot[1], spot[2]) in spot[0].cells:
        return _by_cell(line, _now(spot), right, days, word, ask, lang)
    if other:
        return _by_words(line, other, _text(problem, "against_file"), right, days, word, ask, lang)
    return ask("the reader names no place")


class Line:
    """The sentence with its figure, and the places in the files that it speaks of: the rows, periods and cases that it names, and of several the
    ones that belong to this figure. Names are compared as they are written, so for a sentence in another language than its files there is none."""

    def __init__(self, quote: str, clear: str, s, x: str, g: Given):
        from engines.sheets import said as S
        self.quote, self.s, self.x, self.g, self.words, self.sets = quote, s, x, g, S._spots(quote), {}
        self.start = s.start if s else max(quote.lower().find(x.lower()), 0)
        self.end = s.end if s else self.start + len(x)
        self.figures = [(m.start, m.end) for m in S.mentions(clear) if s and m.kind == s.kind]
        when = {d: ({d[0]}, self._far(d[0], d[1]), d[0]) for d in S.U.dates(quote) if not d[0] <= self.start < d[1]}
        self.when = [p for d in self._own(when) for p in S.U.periods(d[3])]

    def _far(self, a: int, b: int) -> int:
        lo, hi = (b, self.start) if b <= self.start else (self.end, a)
        between = self.quote[lo:max(lo, hi)]
        return len(between) + 40 * len(re.findall(r"[,;.|\u060c\u061b\n](?!\d)", between))

    def _own(self, marks: dict) -> dict:
        """{mark: how far it is}, those that belong to the figure. marks: {mark: (where its words stand, how far, where it begins)}. A longer name takes the words of a
        shorter one. As many names as figures, one after the other, go in pairs; else the nearest counts."""
        marks = {k: v for k, v in marks.items() if not any(v[0] < w[0] for w in marks.values())}
        spots, n = sorted({b for _, _, b in marks.values()}), len(self.figures)
        if n > 1 and len(spots) == n and (self.start, self.end) in self.figures and (spots[-1] < self.figures[0][0] or spots[0] > self.figures[-1][0]):
            mine = spots[self.figures.index((self.start, self.end))]
            return {k: 0 for k, (_, _, b) in marks.items() if b == mine}
        near = min((d for _, d, _ in marks.values()), default=0)
        return {k: d for k, (_, d, _) in marks.items() if d == near}

    def named(self, label: str):
        """(where the words of this label stand in the sentence, how far from the figure, where it begins), or None."""
        from engines.sheets import said as S
        if label not in self.sets:
            want, at = S._set(label) or set(S.toks(label)), {}
            for a, b, w in self.words:
                if w in want or w in S.toks(label):
                    at[w] = min(at.get(w, (10 ** 6, 0)), (self._far(a, b), a))
            self.sets[label] = ({a for _, a in at.values()}, max(at[w][0] for w in want), min(at[w][1] for w in want)) if want and want <= at.keys() else None
        return self.sets[label]

    def period(self, date) -> bool | None:
        from engines.sheets import said as S
        if not date or not self.when:
            return None
        return any(S.U.same_period(w, S.U.period(date) or str(date)) for w in self.when)

    def places(self, days: bool = False) -> list:
        """The cells the sentence speaks of, of the kind of its figure: [(table, row, column, what the cell is)]."""
        from engines.sheets import said as S
        found = []
        for t in self.g.tables:
            if t.older:
                continue
            cells = _dates(t) if days else {_rc(a): f for a, f in t.figs.items() if _fits(self.s, S.base(f)[0] if f.get("unit") else None)}
            names, cases = (self._own({x: n for x in {x for f in cells.values() for x in some(f)} if (n := self.named(x))}) for some in (_names, _cases))
            for (r, c), f in cells.items():
                name = min((names[x] for x in _names(f) if x in names), default=None)
                case = min((cases[x] for x in _cases(f) if x in cases), default=None)
                when = self.period(f.get("date"))
                if when is not False and not name is case is None:
                    found.append((min(x for x in (name, case) if x is not None), (name is not None and (case is not None or not _cases(f)), name is not None and case is not None), bool(when), (t, r, c, f)))
        for i, best in ((0, min), (1, max), (2, max)):
            top = best((x[i] for x in found), default=None)
            found = [x for x in found if x[i] == top]
        money = [x for x in found if not days and self.s.kind == "money" and S.base(x[3][3])[0] == "money" and x[3][3].get("unit")]
        return [x[3] for x in money or found]              # beside a column in EGP, one of units is not what "EGP 120,500" speaks of

    def doubt(self, t: Table, f: dict) -> str:
        """Why it isn't certain that the figure is meant to be the one of this cell: the sentence names the row and says nothing of the column or the
        sheet, or its figure may be a change, a share or a limit, which is something else than the value itself. "" when nothing speaks for that."""
        from engines.sheets import book as B
        from engines.sheets import said as S
        if not all(any(map(self.named, some)) for some in (_names(f), _cases(f)) if some) and not self.only_amount(t, f):
            return "the sentence does not name the row and the column"
        if f.get("column") and not self.named(f["column"]) and not self.only_amount(t, f) and any(_names(y) == _names(f) and y.get("column") not in ("", None, f["column"]) for y in t.figs.values()):
            return "the row has other columns, and the sentence names none"
        both = [{a for x in some if (n := self.named(x)) for a in n[0]} for some in (_names(f), _cases(f))]
        if both[0] and both[0] == both[1] and any(y is not f and (_names(y) == _names(f) or y.get("case") == f.get("case")) and _same(self.s, S.base(y)[1], bool(y.get("unit")), S.U.parts(y.get("unit") or "")[0]) for y in t.figs.values()):
            return "one word names the row and the column, and another cell of them has the figure"
        same = {(x.id, y["value"]) for x in self.g.tables if not x.older for y in x.figs.values() if _names(y) == _names(f) and y.get("case") == f.get("case")
                and (not y.get("date") or not f.get("date") or S.U.same_period(S.U.period(y["date"]) or str(y["date"]), S.U.period(f["date"]) or str(f["date"])))}
        if len({v for _, v in same}) > 1 and len({i for i, _ in same}) > 1 and not self.named(t.sheet):
            return "that row stands in several sheets with other values"
        ahead = min((self.named(x)[2] for x in (*_names(f), *_cases(f)) if self.named(x)), default=0)
        if ahead > self.end and any(self.end <= m.start and m.end <= ahead for m in S.mentions(self.quote)):
            return "the name belongs to another figure"
        fact = next((x for x in B.facts(self.quote, self.g.figs, self.g.texts) if x["start"] <= self.start < x["end"]), None)
        if fact and any(w["of"] for w in fact["worked"]):
            return "the figure may be a change or a share"
        near = (S._set(text[a:b]) for _, text in self.g.texts for a, b in S._sentences(text) if any(_same(self.s, m.value, m.kind != "num", m.cur) for m in S.mentions(text[a:b])))
        return "a text of the files gives the figure in a line of its own" if any(len(x & S._set(self.quote)) >= 2 for x in near) else ""

    def only_amount(self, t: Table, f: dict) -> bool:
        """"North made EGP 120,500": the sentence has no word for the column, and the row it names has one amount of money."""
        from engines.sheets import said as S
        money = [x for x in self.g.tables if not x.older for y in x.figs.values() if (_names(y), y.get("case")) != (_names(f), f.get("case")) or x is t
                 if S.base(y)[0] == "money" and any(map(self.named, [*_names(y), *_cases(y)]))]
        return self.s.kind == "money" and S.base(f)[0] == "money" and bool(f.get("unit")) and len(money) == 1 and money[0] is t

    def equal(self):
        """Every place of the files with the value of the figure, whatever it stands for."""
        from engines.sheets import said as S
        for t in self.g.tables:
            for a, f in t.figs.items():
                if _same(self.s, S.base(f)[1], bool(f.get("unit")), S.U.parts(f.get("unit") or "")[0]):
                    yield t, a
        for name, text in self.g.texts:
            for m in S.mentions(text):
                if _same(self.s, m.value, m.kind != "num", m.cur):
                    yield name, m

    def borne_out(self, dated: bool = False, other: tuple | None = None) -> str:
        """Where the figure stands for what the sentence says. dated: the objection is to a year, so only a place with a period settles it. A
        sentence that fits several cells with other values is borne out by none of them; only "owes 12,800", which names no period, means the last
        one of its row, unless the reader points to another period of that row (other)."""
        from engines.sheets import said as S
        places = self.places()
        if len({round(S.base(f)[1], 9) for *_, f in places}) > 1:
            dates = {k: (y, int("0" + "".join(filter(str.isdigit, part)))) for k, (*_, f) in enumerate(places) if (p := S.U.period(f.get("date") or "")) for y, part in [S.U.key(p)]}
            row = {(t.id, *_names(f), f.get("case")) for t, _, _, f in places}
            sure = len(row) == 1 and len(dates) == len(places) and not self.when and not any(p[:3] == other for p in places)
            places = [places[k] for k in dates if dates[k] == max(dates.values())] if sure else []
        for t, r, c, f in places:
            v, unit, k = S.base(f)[1], f.get("unit") or "", _in_twin(t, r, c)
            if _same(self.s, v, bool(unit), S.U.parts(unit)[0]) and (unit or self.s.kind == "num" or abs(self.s.value - abs(v)) <= _slack(self.s)) \
                    and not (dated and not self.period(f.get("date"))) and not (k and t.older is None and k[0].cells[k[1:]] != t.cells[r, c]):
                return _place(t, r, c)
        return next((name for name, text in self.g.texts for a, b in S._sentences(text) if not dated and self.same_words(text[a:b])
                     and any(_same(self.s, m.value, m.kind != "num", m.cur) for m in S.mentions(text[a:b]))), "")

    def date_stands(self, day: str) -> str:
        from engines.sheets import said as S
        places = self.places(days=True)
        return next((_place(t, r, c) for t, r, c, f in places if all(not _other_day(day, p[3]["day"]) for p in places)), "") \
            or next((name for name, text in self.g.texts for a, b in S._sentences(text) if self.same_words(text[a:b])
                     and any(not _other_day(day, d[3]) for d in S.U.dates(text[a:b]))), "")

    def term(self, words: str, day: str, right: str):
        """(the file, "3 April 2026 + 24", its end, whether the sentence names both), of a day so many days, weeks, months or years after another: both
        stand in one text or row. Which of the four it is shows in the day that comes out: the one of the sentence, or the one the reader gives."""
        from engines.sheets import said as S
        def named(text: str) -> tuple:
            return {d: x[3] for x in S.U.dates(text) if (d := _date(x[3]))}, {int(m.n) for m in S.mentions(S.U.undated(text)) if m.kind == "num" and m.n == int(m.n) and 1 <= m.n <= 600}
        (starts, spans), (_, many) = named(words), named(self.quote)
        own = [x[3] for x in S.U.dates(self.quote) if _day(x[3])[1] and x[3] != day]
        rows = [(t.name, " | ".join(_shown(t, *k) for k in sorted(t.cells) if k[0] == r)) for t in self.g.tables for r in sorted({r for r, _ in t.cells})] if starts and spans else []
        for want in (day, right) if starts and spans and _day(day)[1] else ():
            for name, text in [*self.g.texts, *rows]:
                there, n_there = named(text)
                for d, n in itertools.product(starts.keys() & there.keys(), spans & n_there):
                    for months, days in ((0, n), (0, 7 * n), (n, 0), (12 * n, 0)):
                        y, m = divmod(d.month - 1 + months, 12)
                        if d.year + y > 2200:
                            continue
                        end = date(d.year + y, m + 1, min(d.day, monthrange(d.year + y, m + 1)[1])) + timedelta(days)
                        if want and _day(want)[1] and (abs((end - w).days) <= 1 if (w := _date(want)) else (end.year, end.month) == _day(want)[:2]):
                            return name, f"{there[d]} + {n}", _date(want) or end, any(not _other_day(x, d) for x in own) and n in many
        return None

    def same_words(self, text: str) -> bool:
        """Does a line of a text speak of the same thing: most of its words without the figures, and no other period?"""
        from engines.sheets import said as S
        bare = S.U.undated(text)
        for m in reversed(S.mentions(bare)):
            bare = bare[:m.start] + " " * (m.end - m.start) + bare[m.end:]
        want, told = S._set(bare), S.U.periods(text)
        return bool(want) and S._cover(want, S._set(self.quote)) >= .75 and not (told and self.when and not any(self.period(p) for p in told))


    def alone(self, text: str) -> bool:
        """Is this line of a text the only one that the sentence can mean: its part around the figure ("Revenue in 2023 was 6.8 million EUR", and not
        "group revenue") has no word more, and no other line with the same words has another figure."""
        from engines.sheets import said as S
        cuts = [m.start() for m in re.finditer(r"[,;:\u060c\u061b](?!\d)", self.quote)]
        part = self.quote[max((c + 1 for c in cuts if c < self.start), default=0):min((c for c in cuts if c >= self.end), default=None)]
        more = {w for w in S._set(S.U.undated(part)) - S._set(text) - S._set(self.x) if not w[:1].isdigit()}
        value = {round(m.value, 9) for _, t in self.g.texts for a, b in S._sentences(t) if self.same_words(t[a:b]) for m in S.mentions(t[a:b]) if self.s and m.kind == self.s.kind}
        return not more and len(value) <= 1


def _names(f: dict) -> list:
    """What the row is called: the book has one name, and "Sara Nabil | Finance | 41,000" has two."""
    return list(dict.fromkeys(x for x in (f.get("name"), *f.get("row", ())) if x))


def _cases(f: dict) -> list:
    return [x for x in str(f.get("case") or "").split(", ") if x]


def _dates(t: Table) -> dict:
    """The cells of a table that hold a day, with the head of their column and the words of their row."""
    out = {}
    for (r, c), v in t.cells.items():
        if isinstance(v, (datetime, date)) or isinstance(v, str) and _date(v):
            head = next((str(x) for y in range(r - 1, 0, -1) if isinstance(x := t.cells.get((y, c)), str) and not _date(x)), "")
            row = [x for (y, z), x in sorted(t.cells.items()) if y == r and z != c and isinstance(x, str) and not _date(x)]
            out[r, c] = {"name": head, "case": ", ".join(row), "day": _date(v) if isinstance(v, str) else v}
    return out


def _now(spot: tuple) -> tuple:
    """The same place in the version that counts."""
    return _in_twin(*spot) or spot if spot[0].older else spot


def _agrees(line: Line, right: str, value: float, known: bool, cur: str = "") -> bool:
    """Is what the reader calls right this value, when it gives a figure? And the sentence must not have that value too, for something else."""
    from engines.sheets import said as S
    wants = S.mentions(right)
    return (not wants or any(_same(w, value, known, cur) for w in wants)) and not any(_same(m, value, known, cur) for m in S.mentions(line.quote) if m.kind == line.s.kind)


def _agrees_on_day(line: Line, right: str, day) -> bool:
    from engines.sheets import said as S
    wants, others = ([d[3] for d in S.U.dates(t)] for t in (right, line.quote))
    return (not wants or any(not _other_day(w, day) for w in wants)) and not any(d not in line.x and _day(d)[1] and not _other_day(d, day) for d in others)


def _by_cell(line: Line, spot: tuple, right: str, days: list, word: bool, ask, lang: str) -> tuple:
    from engines.review import together as T
    from engines.sheets import said as S
    t, r, c = spot
    v, s, read = t.cells[r, c], line.s, f"{_place(t, r, c)}: {_amount(t, r, c)}."
    day = _dates(t).get((r, c))
    if day and (month := _day(line.x)[1]) and month == _day(day["day"])[1] and not _other_day(line.x, day["day"]):
        return False, "the reader's own cell has it"
    if days and day:
        mine = line.places(days=True)
        if any(p[:3] == spot for p in mine) and len({str(_date(str(p[3]["day"])[:10]) or p[3]["day"]) for p in mine}) == 1 and _other_day(days[0], day["day"]) and _agrees_on_day(line, right, day["day"]):
            return _say(lang, "not", place=_place(t, r, c), have=_shown(t, r, c), x=line.x), "the cell of the sentence has another day"
        return ask("the sentence does not name that cell", read)
    if isinstance(v, str) and word and T._plain(v) == T._plain(line.x):
        return False, "the cell has that name"
    if s is None or word or days or isinstance(v, (str, bool, datetime, date)):
        return ask("code does not read a word", read)
    f = _fig(t, r, c)
    value, unit = S.base(f)[1], f["unit"]
    cur = S.U.parts(unit)[0]
    if _same(s, value, bool(unit), cur):
        if unit or s.kind == "num" or abs(s.value - abs(v)) <= _slack(s):
            return False, "the reader's own cell has it"
        return ask("nothing gives the size of the cell", read)
    mine = line.places()
    row = {(p[0].id, *_names(p[3]), p[3].get("case")) for p in mine}        # one row: without a period in the sentence its figure is none of them
    if not any(p[:3] == spot for p in mine) or len(row) > 1 and any(abs(S.base(p[3])[1] - value) > 1e-9 * max(1, abs(value)) for p in mine):
        return ask("the sentence does not name that cell, or others as well", read)
    if any(_same(s, S.base(p[3])[1], bool(p[3].get("unit")), S.U.parts(p[3].get("unit") or "")[0]) for p in mine):
        return ask("the figure stands in that row for another period, and the sentence names none", read)
    if why := line.doubt(t, f):
        return ask(why, read)
    if not _agrees(line, right, value, bool(unit), cur):
        return ask("the cell has not what the reader calls right", read)
    return _say(lang, "not", place=_place(t, r, c), have=_amount(t, r, c), x=line.x), "the cell of the sentence has another value"


def _by_words(line: Line, other: str, file: str, right: str, days: list, word: bool, ask, lang: str) -> tuple:
    from engines.review import together as T
    from engines.sheets import said as S
    home = next((n for n, text in sorted(line.g.texts, key=lambda x: x[0] != file) if T._there(other, T._plain(text))), "")
    if not home:
        return ask("the words of the reader are in no file")
    shown = "\u201c" + ", ".join(x for c in other[:200].split("|") if (x := c.strip())) + "\u201d"        # a row of a table without its bars
    read, s = f"{home}: {shown}.", line.s
    there = [d for d in S.U.dates(other) if d[2] != "name"] if days else [m for m in S.mentions(other) if s and not word and m.kind == s.kind]
    differs = len(there) == 1 and (_other_day(days[0], there[0][3]) and _agrees_on_day(line, right, there[0][3]) if days else not _same(s, there[0].value, True, there[0].cur) and _agrees(line, right, there[0].value, True, there[0].cur))
    said = next((other[a:b] for a, b in S._sentences(other) if there and there[0].text in other[a:b]), other) if differs and not days else other
    if differs and line.same_words(said) and line.alone(said):
        return _say(lang, "not", place=home, have=shown, x=line.x), "the words of the file have another value"
    return ask("the words of the file may speak of something else", read)


def _by_sum(line: Line, calc: str, at: str, right: str, word: bool, ask, lang: str) -> tuple:
    from engines.review import together as T
    from engines.sheets import said as S
    g, s = line.g, line.s
    calc = _REF.sub(lambda m: ":".join(_newer(m, g)) or m.group(0), calc)
    try:
        results, used = _work_out(calc, _ref(at, g) if at else None, g, line.quote)
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, KeyError, TypeError):
        return ask("the calculation cannot be followed")
    single = sorted({k for _, _, ks in used for k in ks}, key=lambda k: (k[0].name, *k[1:]))
    cells = "; ".join(f"{_place(*k)}: {_amount(*k)}" for k in single) if 0 < len(single) <= 4 else _all(used) or calc.strip("= ")
    formula = _REF.sub(lambda m: _amount(*spot) if not m.group("b") and (spot := _ref(m.group(0), g)) and spot[1:] in spot[0].cells else m.group(0), calc.strip("= "))
    formula = formula if len(single) <= 4 else ""
    read = f"{cells}." + (f" {formula or calc.strip('= ')} = {f'{results[0][0]:,.4f}'.rstrip('0').rstrip('.')}." if len({round(v, 9) for v, _ in results}) == 1 else "")
    if s is None or word:
        ends = [k for k in single if (m := re.fullmatch(r"\s*(MIN|MAX)\s*\([^()]*\)\s*", calc, re.I)) and k[0].cells.get(k[1:]) == (min if m.group(1).upper() == "MIN" else max)(
            v for j in single if isinstance(v := j[0].cells.get(j[1:]), (int, float)))]
        if any(isinstance(v, str) and T._plain(v) == T._plain(line.x) for t, r, _ in ends for (y, _), v in t.cells.items() if y == r):
            return False, "the row of the largest or smallest has that name"
        return ask("code does not read a word", read)
    fit = [(v, k) for v, k in results if _fits(s, k)]
    if any(_same(s, v, k is not None) for v, k in fit):
        # 1.3 percent and 1.3 percentage points are one number and two things: what comes out of 19.3% less 21.4% is points
        tail = S.U.western(right).lower().replace(S.U.western(s.text).lower().strip(" %\u066a"), "").strip(" %\u066a")
        if s.kind == "%" and tail and tail not in S.U.western(line.quote).lower() and "-" in calc and "/" not in calc and all(k == "%" for _, k in fit):
            if _speaks_of_all(line, calc, used):
                return _plain_ids(_say(lang, "gives", cells=cells, sum=formula, have=right, x=line.x), g), "points are told as percent"
            return ask("the number is right and its unit may not be", read)
        return False, "the reader's own calculation gives it"
    fit = [(v, k) for v, k in fit if _agrees(line, right, v, k is not None)]
    if len({round(v, 9) for v, _ in fit}) != 1 or not _speaks_of_all(line, calc, used):
        return ask("the sentence does not name what goes into the calculation", read)
    have = _as_written(s, *fit[0], single)
    return (_plain_ids(_say(lang, "gives", cells=cells, sum=formula or calc.strip("= "), have=have, x=line.x), g), "the calculation of the sentence comes to another value") if have else ask("its value cannot be written like the figure", read)


def _speaks_of_all(line: Line, calc: str, used: list) -> bool:
    """Does the sentence name everything that goes into the calculation: each number, the row and case of each cell, one of the periods; and of a
    whole column its head?"""
    from engines.sheets import said as S
    has = [n for m in S.mentions(line.quote) for n in (m.n, m.value)]
    if any(w[:1].isdigit() and w not in S.toks(line.quote) and float(w) not in _PLAIN and not any(abs(float(w) - n) <= 1e-9 * max(1, abs(n)) for n in has) for w in S.toks(_REF.sub(" ", calc))):
        return False
    when = []
    for t, _, ks in used:
        figs = {k[1:]: _fig(*k) for k in ks if isinstance(k[0].cells.get(k[1:]), (int, float))}
        when += [f["date"] for f in figs.values() if f.get("date")]
        if all(all(any(map(line.named, some)) for some in (_names(f), _cases(f)) if some) and f.get("name") for f in figs.values()):
            continue
        shared = [x for x in set.intersection(*({*_names(f), *_cases(f)} for f in figs.values())) if line.named(x)] if len(figs) > 1 else []
        rest = {_rc(a) for a, f in t.figs.items() if {*_names(f), *_cases(f)} & set(shared) and (not when or f.get("date") in when)} - figs.keys()
        if not shared or len(rest) > 1:                    # one more is the total itself
            return False
    return not when or any(line.period(w) for w in when) or len(set(when)) == 1 and not line.when and len({f.get("date") for t, _, _ in used for f in t.figs.values()}) == 1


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


def _newer(m, g: Given) -> list[str]:
    """The cells of a reference in the newer version of their table; [] when they are no older ones."""
    t = _named(m.group("t"), None, g)
    ends = [_in_twin(t, *_rc(x)) for x in (m.group("a") + m.group("r"), (m.group("b") or "") + (m.group("q") or "")) if x] if t and t.older else []
    return [f"{k[0].id}!{_cell(*k[1:])}" for k in ends] if ends and all(ends) else []


def _fits(s, kind) -> bool:
    """Can a value of this kind be what the figure says? None: no cell gives its unit."""
    return kind is None or kind in {"money": ("money",), "%": ("%", "ratio"), "bps": ("%", "ratio"), "x": ("x", "ratio", "num"), "num": ("num", "ratio", "money", "x")}[s.kind]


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


def _shown_sum(s, g: Given, job) -> bool:
    """Somewhere in the reply, the memo or the slides stands a calculation that gives the figure, with numbers of the files."""
    from engines.sheets import book as B
    from engines.sheets import said as S
    for _, text in _answers(job):
        for line in S.U.western(text).translate({0xd7: "*", 0xf7: "/", 0x2212: "-"}).splitlines():       # "14.9 \u00d7" alone would be a multiple
            bare = line
            for m in S.mentions(line):                     # "\u00a397.7 million" stands in a calculation as one number
                bare = bare[:m.start] + "0" * (m.end - m.start) + bare[m.end:]
            if s.text.strip() not in line:                 # only the calculation that stands beside the figure
                continue
            for m in _SUM.finditer(bare):
                calc = line[m.start():m.end()]
                calc = calc[calc.count(")") < calc.count("(") and calc.startswith("("):]
                try:
                    results, _ = _work_out(calc, None, g, line)
                except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, KeyError, TypeError):
                    continue
                if any(_same(s, v, k not in (None, "num")) for v, k in results) and all(f["at"] or f["digits"] or f["value"] == int(f["value"]) and abs(f["value"]) <= 100 for f in B.facts(calc, g.figs, g.texts)):
                    return True
    return False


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
    "gives": {"en": "{cells}. {sum} = {have}, not {x}.", "fr": "{cells}. {sum} = {have}, et non {x}.", "ar": "{cells}. {sum} = {have}، وليس {x}.", "es": "{cells}. {sum} = {have}, no {x}.",
              "de": "{cells}. {sum} = {have}, nicht {x}."},
    "open": {"en": "This could not be confirmed in the files.", "fr": "Cela n'a pas pu \u00eatre confirm\u00e9 dans les fichiers.", "ar": "تعذر تأكيد ذلك من الملفات.",
             "es": "Esto no se pudo confirmar en los archivos.", "de": "Das lie\u00df sich in den Dateien nicht best\u00e4tigen."},
}


def _say(lang: str, key: str, **words) -> str:
    return _SAY[key].get(lang, _SAY[key]["en"]).format(**words)


def _all(used: list) -> str:
    """"Loans.xlsx, Book, C2 and D2": the cells a sum was made of."""
    by: dict = {}
    for t, c, _ in used:
        by.setdefault(t.name, {}).setdefault(c)
    return "; ".join(f"{n} ({', '.join(cs)})" for n, cs in by.items())


def _place(t: Table, r: int, c: int) -> str:
    f = t.figs.get(_cell(r, c)) or {}
    cases = _cases(f)
    label = ", ".join(x for x in (*f.get("row", ()), *([f["name"]] if f.get("name") else [])) if x not in cases) or next((str(t.cells[r, x]) for x in range(1, c) if isinstance(t.cells.get((r, x)), str)), "")
    head = f.get("date") or next((_shown(t, y, c) for y in range(r - 1, 0, -1) if isinstance(t.cells.get((y, c)), (str, date)) and not _date(str(t.cells[y, c]))), "")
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
    """The one line about the answer, for what is still in it after the agent was told, in plain English (agent/voice.py says it as the answer
    speaks): the sentence and what the files have there, those that are proven first, then those that could not be confirmed; three, and how many more."""
    from dataclasses import replace
    if job is not None and job.lang != "en":
        kept, job = given(job), replace(job, lang="en")
        job.claims_given = kept
        found = [dict(x, told=again) if x.get("told") and x.get("problem") and (again := holds(x["problem"], job)) else x for x in found]
    found = sorted({x.get("told") if x.get("figure") else x.get("said"): x for x in found}.values(), key=lambda x: isinstance(x.get("told"), Ask))
    out = []
    for x in found[:3]:
        said, why = _cut(str(x.get("said") or ""), str((x.get("problem") or {}).get("figure") or "")), x.get("told") or x.get("why") or x["message"]
        out.append(f"\u201c{said}\u201d could not be confirmed in the files." if isinstance(why, Ask) and said else f"\u201c{said}\u201d: {why}" if said and x.get("problem") else str(why))
    return "Please check: " + " ".join(out) + (f" And {len(found) - 3} more." if len(found) > 3 else "") if out else ""


def put_forward(found: list) -> list:
    """[(the figure of the answer, what the files have for it)] of the points told, for agent/voice.py to remember."""
    out = []
    for x in found:
        figure = _numbers(x.get("figure") or (x.get("problem") or {}).get("figure") or "")
        out.append((figure, set() if isinstance(x.get("told"), Ask) else _numbers(x.get("told") or "") - figure))
    return out


def _cut(said: str, figure: str) -> str:
    """The words of the answer around the figure, whole when they are short."""
    if len(said) <= 160:
        return said.rstrip(" .")
    i = max(said.lower().find(figure.lower()), 0)
    a, b = max(0, i - 90), i + len(figure) + 60
    return ("\u2026" if a else "") + said[a:b].partition(" " if a else "\0")[2 if a else 0].rpartition(" ")[0] + "\u2026"
