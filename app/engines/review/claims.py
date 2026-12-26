"""What the answer, a memo or a slide claims, against what the person's files hold: a part of the one reading (engines/review/together.py).

Whether a sentence speaks of the right row, period, name or unit is meaning, and a model reads it. Code gives it what it needs, and
proves what it says. Until 26 December 2026 82 word patterns guessed the meaning, and 57 of 60 new wrong replies passed them.

    for_reader(job) -> Part        the rows of the files with their cells, where the value of each figure stands, and the question
    holds(problem, job) -> str     the reason in plain words, or False: the cell is there and holds another value than the sentence
    GIVEN                          what the chat rests on (agent/sources.py Sources), or a function that gives it, set by the caller who knows it; else read from the job"""
from __future__ import annotations

import ast
import csv
import io
import re
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

REPLY = "the reply"
BOOKS = (".xlsx", ".xlsm")
ROWS = 9000                                                # characters of the rows; the figures of the text come before them
GIVEN: ContextVar = ContextVar("claims_given", default=None)

ASK = """a sentence of the reply, a memo or a slide gives a figure, a count, a date or a name that is not the one the person's files have for what the sentence speaks of: it stands in another row, another period or another case than the sentence says; its unit or size is another (thousand for million, percent for percentage points); its digits are in another order; or a sum, a difference, a share, a growth rate, an average or a comparison does not come out. Go through every sentence with a figure or a date, in whatever language it is written: find the cells under [rows], or the words of an attached text, that it speaks of, and work it out. [figures] says where code found each value. It compared values only: one that stands nowhere may still be right when it can be worked out, and one that stands somewhere may stand in another row than the sentence says. Fields: "quote" the sentence; "figure" the wrong figure, date or name as the sentence writes it; "at" the cell that has the right one, as "T1!D4"; "calc" instead of "at" when it has to be worked out, from cells and the numbers of the texts with + - * / ( ) SUM AVERAGE MIN MAX COUNT, such as "(T1!D4-T1!C4)/T1!C4" or "SUM(T1!D4:D6)"; for a text without cells "against" its exact words and "against_file" its name; "right" the figure as the sentence has to give it. When the sentence takes a figure from the files that is in none of them and cannot be worked out, "at" is "nowhere". No fault: a figure that is right at the places it is written with, or after a word like "about" or "nearly"; one that the person gave or asked to assume; one that the sentence itself calls an example, a plan or an earlier version; what a step of this turn worked out; something the files say nothing about."""


@dataclass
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
def holds(problem: dict, job) -> str | bool:
    """Does the file say something else than the sentence? The reason, with both values, or False. What cannot be worked out is not said."""
    from engines.review import together as T
    g, quote = given(job), " ".join(T._line(problem.get("quote")).split())
    figure, right = (" ".join(T._line(problem.get(k)).split()) for k in ("figure", "right"))
    at, calc, other = (" ".join(T._line(problem.get(k)).split()) for k in ("at", "calc", "against"))
    if not quote or not figure or T._plain(figure) not in T._plain(quote):
        return False
    said = _said(figure, quote)
    if at.lower().strip(". ") == "nowhere":
        return _nowhere(said, quote, g, job.lang)
    if calc:
        return _calculated(calc, at, said, figure, right, quote, g, job.lang)
    if at:
        return _in_cell(at, said, figure, right, quote, g, job.lang)
    if other:
        return _in_words(other, T._line(problem.get("against_file")), said, figure, quote, g, job.lang)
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


def _worth(f: dict) -> tuple[float, bool]:
    """(what a figure of the book is worth in full, whether its unit is known)."""
    from engines.sheets import said as S
    return S.base(f)[1], bool(f["unit"])


def _same(s, value: float, known: bool) -> bool:
    """Is the figure of the sentence this value? Without a unit in the file its size and its percent sign are open."""
    v = abs(value)
    tries = [(s.value, _slack(s))]
    if s.kind == "%":
        tries.append((s.n, _slack(s) / s.scale))
    if known and s.kind != "num":                          # a bare number is told in the unit of its table
        return any(abs(x - v) <= slack for x, slack in tries)
    return any(abs(x - v * k) <= slack for x, slack in tries + [(s.n, _slack(s) / s.scale)] for k in (1, 1e3, 1e6, 1e9, 1e-3, 1e-6))


def _in_cell(at: str, s, figure: str, right: str, quote: str, g: Given, lang: str):
    spot = _ref(at, g)
    if not spot or (spot[1], spot[2]) not in spot[0].cells:
        return False
    t, r, c = spot
    v = t.cells[r, c]
    if isinstance(v, (datetime, date)):
        return _say(lang, _place(t, r, c), _shown(t, r, c), figure) if _other_day(figure, v) else False
    if isinstance(v, str):
        from engines.review import together as T
        if s is None and T._plain(v) and T._plain(v) not in T._plain(quote) and T._plain(figure) != T._plain(v) and T._plain(right or v) in T._plain(v):
            return _say(lang, _place(t, r, c), _shown(t, r, c), figure)
        return False
    f = t.figs.get(_cell(r, c))
    value, known = _worth(f) if f else (float(v), False)
    if s is None or _same(s, value, known):
        return False
    return _say(lang, _place(t, r, c), _amount(t, r, c), figure)


def _in_words(other: str, file: str, s, figure: str, quote: str, g: Given, lang: str):
    from engines.review import together as T
    from engines.sheets import said as S
    home = next((n for n, text in sorted(g.texts, key=lambda x: x[0] != file) if T._there(other, T._plain(text))), "")
    if not home:
        return False
    if s is None:
        days = [x for x in S.U.dates(other) if x[2] != "name"]
        if not days or not S.U.dates(figure) or not all(_other_day(figure, x[3]) for x in days):
            return False
    else:
        there = S.mentions(other)
        if not there or any(_same(s, x.value, x.kind != "num") for x in there):
            return False
    return _say(lang, home, f"\u201c{other[:160]}\u201d", figure)


def _calculated(calc: str, at: str, s, figure: str, right: str, quote: str, g: Given, lang: str):
    from engines.sheets import said as S
    if s is None:
        return False
    try:
        got = _work_out(calc, _ref(at, g) if at else None, g, quote)
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, KeyError):
        return False
    value, known, used, parts = got
    if _same(s, value, known):
        # 1.3 percent and 1.3 percentage points are one number and two things: proven when the difference of two percents is told as a percent
        tail = S.U.western(right).lower().replace(S.U.western(s.text).lower().strip(" %\u066a"), "").strip(" %\u066a")
        points = s.kind == "%" and tail and tail not in S.U.western(quote).lower() and len(parts) == 2 and all(f and f["unit"] == "%" for f in parts) and "-" in calc and "/" not in calc
        return _say(lang, _all(used), right, figure) if points else False
    return _say(lang, _all(used), _as_written(s, value), figure)


def _nowhere(s, quote: str, g: Given, lang: str):
    from engines.sheets import book as B
    if s is None or not g.whole:
        return False
    fact = next((f for f in B.facts(quote, g.figs, g.texts) if f["start"] <= s.start < f["end"]), None)
    return _SAY["nowhere"].get(lang, _SAY["nowhere"]["en"]).format(x=s.text.strip()) if fact and not fact["at"] and not any(w["named"] for w in fact["worked"]) else False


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


_MORE = {"SUM": sum, "AVERAGE": lambda x: sum(x) / len(x), "MIN": min, "MAX": max, "COUNT": len}
_PLAIN = {1, 2, 4, 12, 52, 100, 360, 365, 1000, 10000, 1000000}


def _work_out(calc: str, spot, g: Given, quote: str) -> tuple[float, bool, list, list]:
    """(the value, are the units of all cells known, [the cells as they are named], their figures). A number in the sum that is in no text is refused."""
    from engines.sheets import said as S
    cells, used, figs, known, last = {}, [], [], True, spot[0] if spot else None

    def one(t: Table, r: int, c: int) -> float:
        nonlocal known
        v, f = t.cells.get((r, c)), t.figs.get(_cell(r, c))
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError("no number in " + _cell(r, c))
        x, k = _worth(f) if f else (float(v), False)
        known = known and k
        figs.append(f)
        return -abs(x) if v < 0 else x

    def name(m) -> str:
        nonlocal last
        t = last = _named(m.group("t"), last, g)
        if t is None:
            raise ValueError("no such table")
        r, c = _rc(m.group("a") + m.group("r"))
        if m.group("b"):
            q, d = _rc(m.group("b") + m.group("q"))
            if (q - r + 1) * (d - c + 1) > 5000:
                raise ValueError("too many cells")
            got = [one(t, y, x) for y in range(r, q + 1) for x in range(c, d + 1) if isinstance(t.cells.get((y, x)), (int, float))]
        else:
            got = one(t, r, c)
        used.append((t, m.group("a") + m.group("r") + (f":{m.group('b')}{m.group('q')}" if m.group("b") else "")))
        cells[f"v{len(cells)}"] = got
        return f" v{len(cells) - 1} "
    text = _REF.sub(name, S.U.western(calc).replace("\u00d7", "*").replace("\u00f7", "/").replace("\u2212", "-").lstrip("= "))
    text = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text))
    told = {round(x, 9) for t in [quote, *(t for _, t in g.texts)] for s in S.mentions(t) for x in (s.n, s.value)}

    def go(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            if n.value not in _PLAIN and round(float(n.value), 9) not in told:
                raise ValueError("a number that is in no text")
            return float(n.value)
        if isinstance(n, ast.Name) and n.id in cells:
            return cells[n.id]
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            return -go(n.operand) if isinstance(n.op, ast.USub) else go(n.operand)
        if isinstance(n, ast.BinOp):
            a, b = go(n.left), go(n.right)
            return a + b if isinstance(n.op, ast.Add) else a - b if isinstance(n.op, ast.Sub) else a * b if isinstance(n.op, ast.Mult) else a / b if isinstance(n.op, ast.Div) else _no()
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id.upper() in _MORE and not n.keywords:
            flat = [x for y in map(go, n.args) for x in (y if isinstance(y, list) else [y])]
            return float(_MORE[n.func.id.upper()](flat)) if flat else _no()
        return _no()
    value = go(ast.parse(text.strip(), mode="eval").body)
    if isinstance(value, list) or not used and not cells and value != value:
        _no()
    return float(value), known or not used, used, figs


def _no():
    raise ValueError("not a plain sum")


# ---- words for the agent and the person -------------------------------------------------------------------------------------------------
_SAY = {
    "not": {"en": "{place}: {have}, not {x}.", "fr": "{place} : {have}, et non {x}.", "ar": "{place}: {have}، وليس {x}.", "es": "{place}: {have}, no {x}.", "de": "{place}: {have}, nicht {x}."},
    "nowhere": {"en": "{x} is in none of the files, and does not follow from them.", "fr": "{x} ne figure dans aucun des fichiers et ne s'en d\u00e9duit pas.",
                "ar": "{x} غير موجود في أي من الملفات، ولا يمكن حسابه منها.", "es": "{x} no est\u00e1 en ninguno de los archivos ni se deduce de ellos.",
                "de": "{x} steht in keiner der Dateien und folgt auch nicht aus ihnen."},
    "check": {"en": "Please check: ", "fr": "\u00c0 v\u00e9rifier : ", "ar": "يرجى التحقق: ", "es": "Por favor, compruebe: ", "de": "Bitte pr\u00fcfen: "},
}


def _say(lang: str, place: str, have: str, figure: str) -> str:
    return _SAY["not"].get(lang, _SAY["not"]["en"]).format(place=place, have=have, x=figure)


def _all(used: list) -> str:
    """"Loans.xlsx, Book, C2 and D2": the cells a sum was made of."""
    by: dict = {}
    for t, c in used:
        by.setdefault(t.name, dict.fromkeys(())).setdefault(c)
    return "; ".join(f"{n} ({', '.join(cs)})" for n, cs in by.items()) or "="


def _place(t: Table, r: int, c: int) -> str:
    f = t.figs.get(_cell(r, c)) or {}
    label = f.get("name") or next((str(t.cells[r, x]) for x in range(1, c) if isinstance(t.cells.get((r, x)), str)), "")
    head = f.get("date") or next((_shown(t, y, c) for y in range(r - 1, 0, -1) if isinstance(t.cells.get((y, c)), (str, date))), "")
    what = ", ".join(x for x in (label, f.get("case") or "", head) if x)
    return f"{t.name} {_cell(r, c)}" + (f" ({what})" if what else "")


def _amount(t: Table, r: int, c: int) -> str:
    """The value of a cell with its unit, as the person can compare it with the sentence."""
    from engines.sheets import book as B
    f = t.figs.get(_cell(r, c))
    return B.show(f) if f and f["unit"] else _shown(t, r, c)


def _as_written(s, value: float) -> str:
    """The right value in the shape of the figure it takes the place of: "$2.9 million" for "$3.9 million"."""
    digits = re.search(r"\d[\d.,\u00a0\u202f ]*\d|\d", s.text)
    v = abs(value) / s.scale
    new = f"{v:,.{s.places}f}" if s.kind != "%" or abs(value) <= 20 else f"{abs(value):,.{s.places}f}"
    if not digits:                                         # digits of another script
        return new
    old = digits.group(0)
    if s.places and "," in old and old.rfind(",") > old.rfind("."):       # 1 295,5
        new = new.replace(",", "\u00a0").replace(".", ",")
    elif "\u00a0" in old or "\u202f" in old or " " in old:
        new = new.replace(",", "\u00a0")
    return s.text.replace(old, new).strip()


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
