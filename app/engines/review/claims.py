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
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

REPLY = "the reply"
BOOKS = (".xlsx", ".xlsm")
ROWS = 9000                                                # characters of the rows; the figures of the text come before them
GIVEN: ContextVar = ContextVar("claims_given", default=None)

ASK = """a sentence of the reply, a memo or a slide gives a figure, a count, a date or a name that is not the one the person's files have for what the sentence speaks of: it stands in another row, another period or another case than the sentence says; its unit or size is another (thousand for million, percent for percentage points); its digits are in another order; or a sum, a difference, a share, a growth rate, an average or a comparison does not come out. Go through every sentence with a figure or a date, in whatever language it is written: find the cells under [rows], or the words of an attached text, that it speaks of, and work it out. [figures] says where code found each value. It compared values only: one that stands nowhere may still be right when it can be worked out, and one that stands somewhere may stand in another row than the sentence says. Fields: "quote" the sentence; "figure" the wrong figure, date, name or word as the sentence writes it (for "rose" where it fell, the word and not the figure beside it); "at" the cell that has the right one, as "T1!D4"; "calc" instead of "at" when it has to be worked out, from cells and the numbers of the texts with + - * / ^ ( ) SUM AVERAGE MIN MAX COUNT, such as "(T1!D4-T1!C4)/T1!C4", "SUM(T1!D4:D6)" or "$140 million - $98 million"; when the wrong one is the largest or the smallest, both: "at" the name of the right one and "calc" such as "MAX(T1!D4:D9)"; for a text without cells "against" its exact words and "against_file" its name; "right" the figure as the sentence has to give it, and nothing else. When a figure is taken from the files but belongs to something else there, give the right one; only when the files have no right one for what the sentence speaks of, "at" is "nowhere". No fault: a figure that is right at the places it is written with, or after a word like "about" or "nearly"; one that the person gave or asked to assume; one that the sentence itself calls an example, a plan or an earlier version; what a step of this turn worked out; something the files say nothing about."""


@dataclass(eq=False)
class Table:
    """One sheet of a workbook, or a CSV, with its cells by address."""
    id: str                                                # "T1", as the reader names it
    file: str
    sheet: str
    cells: dict                                            # {(row, column): what the cell holds}
    figs: dict = field(default_factory=dict)               # {"D4": figure of the book}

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
def rests_on(root, words=(), made=(), hand=(), pages=(), steps=(), skip=()):
    """The one list of sources (agent/sources.py) with what an answer may rest on besides: the workbooks this chat made, and what the steps
    of the turn gave back. steps: (name, text)."""
    from meshpool_harness.agent import sources as SRC
    out = SRC.listed(root, words, skip, made, pages, hand)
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
    src = _sources(job)
    out = Given(whole=src.whole)
    books = [f.path for f in job.files if f.kind == "model"]
    for name, text, path in src.without([f.path for f in job.files]).items:
        if path is not None and path.suffix.lower() in BOOKS:
            books.append(path)
        elif path is not None and path.suffix.lower() == ".csv":
            _csv(out, path)
        elif text.strip():
            out.texts.append((name, text))
    for p in dict.fromkeys(Path(b) for b in books):
        _workbook(out, p)
    job.claims_given = out
    return out


def _add(out: Given, file: str, sheet: str, cells: dict, figs: dict) -> None:
    if cells:
        out.tables.append(Table(f"T{len(out.tables) + 1}", file, sheet, cells, figs))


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
        for ws in wb.worksheets:
            cells = {(r, c): v for r, row in enumerate(ws.iter_rows(values_only=True, max_row=2000, max_col=80), 1) for c, v in enumerate(row, 1) if v not in (None, "")}
            mine = figs.get(ws.title, {})
            for a, f in mine.items():                      # a formula whose result nobody saved is worked out by the book
                cells.setdefault(_rc(a), f["value"])
            _add(out, path.name, ws.title, cells, mine)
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
def for_reader(job):
    """The part of this lane, or None when the text has no figure or there is nothing to hold it against."""
    from engines.review import together as T
    said = [(REPLY, job.reply or "")] + [(f.path.name, "\n".join([t for _, t, _ in f.lines] + [" | ".join(map(str, r)) for _, rows in f.tables for r in rows]))
                                         for f in job.files if f.kind != "model"]
    said = [(n, t) for n, t in said if any(c.isdigit() for c in t)]
    if not said:
        return None
    g = given(job)
    if not g.tables and not any(any(c.isdigit() for c in t) for _, t in g.texts):
        return None
    lines, near = figures(said, g)
    return T.Part(name="the figures of the answer against the files", asks={"claim": ASK}, facts="\n".join(["[figures]", *lines, "", rows(g, near, " ".join(t for _, t in said))]),
                  texts={REPLY: job.reply} if (job.reply or "").strip() else {}, holds=holds, again=True)


def figures(said: list, g: Given) -> tuple[list[str], list]:
    """(a line for each figure of the texts, the places the lines name). Code says where a value stands and judges nothing."""
    from engines.sheets import book as B
    lines, near, seen = [], [], set()
    for name, text in said:
        for f in B.facts(text, g.figs, g.texts):
            key = (name, f["text"].strip())
            if key in seen or len(lines) >= 60:
                continue
            seen.add(key)
            near += f["at"] + [p for w in f["worked"] for p in w["of"]]
            here = [_told(p, g) for p in f["at"][:4]]
            how = [f"{w['how']} = {w['shown']} ({'; '.join(_told(p, g) for p in w['of'][:3])})" for w in f["worked"][:2] if w["named"]]
            also = [f"the same digits, another size: {_told(p, g)}" for p in f["digits"][:2]]
            lines.append(f"{name}, {f['text'].strip()}: " + ("; ".join([*here, *(["and more"] if f["more"] or len(f["at"]) > 4 else []), *also, *how]) or "stands nowhere"))
    return lines, near


def _told(p: dict, g: Given) -> str:
    t = _table(g, p.get("file", ""), p.get("sheet", ""))
    if t and p.get("cell"):
        what = ", ".join(x for x in (p.get("row"), p.get("period"), p.get("case")) if x)
        return f"{t.id}!{p['cell']} {what}: {p.get('shown', '')}"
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


def rows(g: Given, near: list, words: str) -> str:
    """The tables with their addresses. When they are too long: the headers, then the rows a figure stands in, then those the text names."""
    from engines.sheets import said as S
    named, spots = S._set(words), {(p.get("file"), p.get("sheet"), _rc(p["cell"])[0]) for p in near if p.get("cell")}
    todo = []                                              # (what goes in first, table, row, the line)
    for t in g.tables:
        by: dict = {}
        for r, c in t.cells:
            by.setdefault(r, []).append(c)
        head = sorted(by)[:3]
        for r in sorted(by):
            line = f"{r}: " + " | ".join(f"{_cell(r, c).rstrip('0123456789')} {_shown(t, r, c)}" for c in sorted(by[r])[:24])
            label = " ".join(str(t.cells[r, c]) for c in by[r] if isinstance(t.cells[r, c], str))
            todo.append((0 if r in head else 1 if (t.file, t.sheet, r) in spots else 2 if S._set(label) & named else 3, t, r, line))
    room, taken = ROWS, set()
    for i in sorted(range(len(todo)), key=lambda i: todo[i][0]):
        room -= len(todo[i][3]) + 1
        if room < 0:
            break
        taken.add(i)
    out, last, left = ["[rows] row number: column and cell"], None, False
    for i, (_, t, _, line) in enumerate(todo):
        if t is not last:
            out.append(f"{t.id} = {t.name}")
            last, left = t, False
        if i in taken:
            out.append(line)
            left = False
        elif not left:
            out.append("(rows are left out here)")
            left = True
    return "\n".join(out)


# ---- the proof ------------------------------------------------------------------------------------------------------------------------
class Ask(str):
    """Not a fact but a question to the person: the files speak of it, and code cannot tell which of the two is right."""


def holds(problem: dict, job) -> str | bool:
    """Does the file say something else than the sentence? The reason, with both values, an Ask when code cannot settle it, or False when the
    files bear the sentence out or the objection cannot be followed. A value in the reason was read from a cell or a text, or worked out."""
    from engines.review import together as T
    g, quote = given(job), " ".join(T._line(problem.get("quote")).split())
    figure, right, at, calc, other = (" ".join(T._line(problem.get(k)).split()) for k in ("figure", "right", "at", "calc", "against"))
    if not quote or not figure or T._plain(figure) not in T._plain(quote):
        return False
    said = _said(figure, quote)
    if at.lower().strip(". ") == "nowhere":
        return _nowhere(said, quote, other, g, job.lang)
    if said is None and at and (name := _name(at, calc, figure, right, quote, g, job.lang)) is not None:
        return name
    if calc:
        return _calculated(calc, at, said, figure, right, quote, g, job.lang)
    if at:
        return _in_cell(at, said, figure, right, g, job.lang)
    if other:
        return _in_words(other, T._line(problem.get("against_file")), said, figure, right, g, job.lang)
    return False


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
    """The unit of a cell: its own, or the one that the column, the row, the sheet, a title above or the file gives; "" when nothing says it."""
    from engines.sheets import units as U
    f = t.figs.get(_cell(r, c))
    if f and f["unit"]:
        return f["unit"]
    above = [t.cells.get((y, c)) for y in range(r - 1, 0, -1)]
    titles = [v for (y, x), v in sorted(t.cells.items()) if y < r and x == 1 and not any(k[0] == y and k[1] > 1 for k in t.cells)]
    for words in [*above, *(t.cells.get((r, x)) for x in range(1, c)), t.sheet, *reversed(titles), Path(t.file).stem]:
        if isinstance(words, str) and (u := U.label_unit(words)[1] or U.parse_unit(words) or _tail(words)) and (u in ("%", "x", "bps") or U.money(u)):
            return u
    return ""


def _tail(words: str) -> str:
    """The unit a title ends with, with its size: "Umsatz in Mio. EUR", "Value USD"."""
    from engines.sheets import said as S
    ws = words.split()
    for n in (3, 2, 1):
        got = S.mentions("1 " + " ".join(ws[-n:])) if len(ws) > n else []
        if len(got) == 1 and got[0].kind == "money" and got[0].cur and len(got[0].text.strip()) == len("1 " + " ".join(ws[-n:])):
            return got[0].unit
    return ""


def _fig(t: Table, r: int, c: int) -> dict:
    """The cell as a figure of the book, with the unit that counts for it."""
    f = t.figs.get(_cell(r, c)) or {"value": float(t.cells[r, c]), "name": "", "format": ""}
    return dict(f, unit=_unit(t, r, c))


def _same(s, value: float, known: bool) -> bool:
    """Is the figure of the sentence this value? Without a unit in the file its size and its percent sign are open."""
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
    if isinstance(v, (datetime, date)):
        return _say(lang, _place(t, r, c), _shown(t, r, c), figure) if _other_day(figure, v) else False
    if s is None or isinstance(v, (str, bool)):
        return False
    f = _fig(t, r, c)
    if not _same(s, S.base(f)[1], bool(f["unit"])):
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
    if not isinstance(v, str) or not T._plain(v):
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


def _in_words(other: str, file: str, s, figure: str, right: str, g: Given, lang: str):
    from engines.review import together as T
    from engines.sheets import said as S
    home = next((n for n, text in sorted(g.texts, key=lambda x: x[0] != file) if T._there(other, T._plain(text))), "")
    if not home:
        return False
    line = f"\u201c{other[:200]}\u201d"
    if s is None:
        days = [x for x in S.U.dates(other) if x[2] != "name"]
        if S.U.dates(figure):
            return _say(lang, home, line, figure) if days and all(_other_day(figure, x[3]) for x in days) else False
        words, other = T._plain(figure), T._plain(other)
        return _ask(lang, home, line, figure) if words not in other and (b := T._plain(right)) and (b in other or not any(c.isdigit() for c in b) and b != words) else False
    there = S.mentions(other)
    if not there:
        return False
    if not any(_same(s, x.value, x.kind != "num") for x in there):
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


def _date(words: str) -> date | None:
    """A date that gives its day, month and year; None when a part is left out or could be read two ways."""
    y, m, nums = _day(words)
    rest = nums - {y}
    try:
        return date(y, m, rest.pop()) if y and m and len(rest) == 1 else None
    except ValueError:
        return None


def _nowhere(s, quote: str, other: str, g: Given, lang: str):
    """The reader finds the figure in no file. Where it does stand, that is the finding: the place shows what it belongs to."""
    from engines.review import together as T
    from engines.sheets import book as B
    from engines.sheets import said as S
    if s is None:                                          # a word is wrong: the figure beside it shows where it comes from
        s = next((x for x in S.mentions(quote) if any(_same(x, y.value, y.kind != "num") for y in S.mentions(other))), None)
    fact = s and next((f for f in B.facts(quote, g.figs, g.texts) if f["start"] <= s.start < f["end"]), None)
    if not fact:
        return False
    if not fact["at"]:
        return _SAY["nowhere"].get(lang, _SAY["nowhere"]["en"]).format(x=s.text.strip()) if g.whole and not any(w["named"] for w in fact["worked"]) else False
    if s.counts or any(_speaks_of(quote, p) for p in fact["at"]):
        return False
    at = sorted(fact["at"], key=lambda p: not (p.get("line") and T._plain(other) in T._plain(str(p["line"]))) if other else 0)[:2]
    return _SAY["else"].get(lang, _SAY["else"]["en"]).format(x=s.text.strip(), place="; ".join(_home(p, g) for p in at))


def _speaks_of(quote: str, p: dict) -> bool:
    """Does the sentence name the row, and no other period than the one of this place? Then the figure stands where the sentence says."""
    from engines.sheets import said as S
    name = " ".join(str(p.get(k) or "") for k in ("row", "case"))
    if not p.get("cell"):                                  # a line of a text: its words without the figures, but "Tranche 2" is a name
        name = S.U.undated(str(p.get("line") or ""))
        for m in reversed([x for x in S.mentions(name) if x.kind != "num"]):
            name = name[:m.start] + " " + name[m.end:]
    want = S._set(name)
    told = S.U.periods(quote)
    when = str(p.get("period") or "")
    return bool(want) and want <= S._set(quote) and not (told and when and S.U.period(when) and not any(S.U.same_period(x, S.U.period(when)) for x in told))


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
    "else": {"en": "In the files, {x} stands for something else: {place}.", "fr": "Dans les fichiers, {x} correspond \u00e0 autre chose : {place}.",
             "ar": "في الملفات، {x} يخص شيئًا آخر: {place}.", "es": "En los archivos, {x} corresponde a otra cosa: {place}.", "de": "In den Dateien steht {x} f\u00fcr etwas anderes: {place}."},
    "off": {"en": "{x} is not what {place} gives.", "fr": "{x} n'est pas ce que donne {place}.", "ar": "{x} ليس ناتج {place}.", "es": "{x} no es lo que da {place}.", "de": "{x} ist nicht das Ergebnis von {place}."},
    "ask": {"en": "Is \u201c{x}\u201d right? {place}: {have}.", "fr": "\u00ab {x} \u00bb est-il juste ? {place} : {have}.", "ar": "هل «{x}» صحيح؟ {place}: {have}.",
            "es": "\u00bfEs correcto \u00ab{x}\u00bb? {place}: {have}.", "de": "Stimmt \u201e{x}\u201c? {place}: {have}."},
    "fits": {"en": "{place}: {have}. Does the sentence fit these figures?", "fr": "{place} : {have}. La phrase correspond-elle \u00e0 ces chiffres ?", "ar": "{place}: {have}. هل تتفق الجملة مع هذه الأرقام؟",
             "es": "{place}: {have}. \u00bfConcuerda la frase con estas cifras?", "de": "{place}: {have}. Passt der Satz zu diesen Zahlen?"},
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
    t = U.western(v).lower()
    nums = {int(x) for x in re.findall(r"\d+", t)}
    year = next((n for n in nums if 1900 <= n <= 2100), 0)
    return year, next((U._MONTHS[w] for w, _, _ in U.cut(t) if w in U._MONTHS), 0), nums


def _other_day(figure: str, v) -> bool:
    """The words give another day, month or year than the file. A part that the words leave out is no difference."""
    y, m, nums = _day(figure)
    fy, fm, have = _day(v)
    return bool(nums) and (bool(y and fy and y != fy) or bool(m and fm and m != fm) or bool(nums - have) and len(have) > 1)


def told(found: list, lang: str) -> str:
    """The one line below the answer, for what is still in it after the agent was told: the sentence of the proof, in the person's language."""
    points = list(dict.fromkeys(x.get("told") or x.get("why") or x["message"] for x in found))[:4]
    return _SAY["check"].get(lang, _SAY["check"]["en"]) + " ".join(points) if points else ""
