"""Where a file still has a value that has been changed: "the rate is 8.5%, not 8%".

    stands("Memo.docx", "interest rate", "8%") -> [{"file": "Memo.docx", "where": "...", "said": "8%", "text": "The rate is 8% ...", "sure": True}]

What was changed, and from what to what, stands in the job sheet (engines/review/job.py), read from the message in any language. This file
only compares: the figure book says what a figure is worth, and the words beside it say which figure it is. The 8% of a tax rate beside an
interest rate of 8% is another figure. sure: the place carries the name of the term. Not sure: the file never names it, so the agent decides."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path


@dataclass
class Spot:
    where: str
    text: str
    name: str = ""                                         # the row and column of a cell, which say what it is; "" in a sentence
    value: object = None                                   # a workbook's cell
    said: tuple = ()                                       # the figures in it, as engines/sheets/said.py reads them


def stands(path, what: str, value: str) -> list[dict]:
    p = Path(path)
    try:
        spots = _spots(p)
    except Exception as e:  # noqa: BLE001 - a file that does not open is told elsewhere
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "oldvalue.stands")
        return []
    from engines.sheets import said as S
    want = S._set(what)
    is_it = _same(value)
    fits = [S._cover(want, S._set(x.name or x.text)) for x in spots]
    best = max((f for f, x in zip(fits, spots) if x.said or is_it(x)), default=0)
    names = {frozenset(S._set(x.name)) for x in spots if x.name} - {frozenset()}
    out = []
    for x, fit in zip(spots, fits):
        said = is_it(x)
        if not said:
            continue
        mine = S._set(x.name or x.text)
        other = max((S._cover(n, mine) for n in names if not n <= want), default=0)       # how well another row's name fits it
        if best and (not fit or fit < best and (x.name or other > fit or _another(x.text, want))):
            continue                                       # the file names the term, and it is not here
        out.append({"file": p.name, "where": x.where, "said": said, "text": " ".join(x.text.split())[:200], "sure": bool(fit) and fit >= other})
    return out


def _another(text: str, want: set) -> bool:
    """Every word of the name that stands here belongs to another name: "tax rate", "taux d'imposition" for "interest rate"."""
    from engines.sheets import said as S
    t = S.toks(text)
    hits = [i for i, w in enumerate(t) if w in want and len(w) > 1]

    def next_to(i: int) -> list[str]:
        out = [t[i - 1]] if i else []
        j = i + 1
        if j < len(t) and (t[j] in S._SMALL or len(t[j]) == 1):
            j += 1
            out += t[j:j + 1]
        elif j < len(t) and not t[j].isascii():
            out.append(t[j])
        return [w for w in out if w not in S._SMALL and len(w) > 1 and w not in want and not w[0].isdigit()]
    return bool(hits) and all(next_to(i) for i in hits)


# ---- is it that value -----------------------------------------------------------------------------------------------------------------
def _same(value: str):
    """A function that gives the words of a spot which are the value, or ""."""
    from engines.sheets import said as S
    from engines.sheets import units as U
    days = [x for x in U.dates(value) if x[2] in ("day", "date")] or ([None] if _day(value) else [])
    nums = [] if days else S.mentions(value)
    if days:
        return lambda x: next((w for w in _dates(x) if _day(w) == _day(value)), "") and x.text
    if nums:
        def number(x: Spot) -> str:
            hits = [next((s.text.strip() for s in x.said if _equal(n, s, bool(x.name))), "") for n in nums]
            return hits[0] if all(hits) else ""
        return number
    plain = _words(value)
    return lambda x: value if plain and f" {plain} " in f" {_words(x.text)} " else ""


def _equal(n, s, cell: bool) -> bool:
    """The same amount in any unit and scale. In a cell without a unit the number that is seen counts."""
    if s.kind == "num" and n.kind != "num":
        return cell and any(abs(n.n - v) <= 1e-9 * max(1, n.n) for v in (s.n, s.n * 100 if n.kind == "%" else s.n))
    if n.kind == "num" and s.kind != "num":
        return abs(n.n - s.n) <= 1e-9 * max(1, n.n)
    kinds = [{"bps": "%"}.get(k, k) for k in (n.kind, s.kind)]
    cur = not n.cur or not s.cur or not n.other_money(s.cur)
    return kinds[0] == kinds[1] and cur and abs(n.value - s.value) <= 1e-6 * max(abs(n.value), 1e-9)


def _day(v) -> date | None:
    from engines.sheets import units as U
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    t = U.western(v).strip()
    for shape in ("%Y-%m-%d", "%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y", "%d.%m.%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(t, shape).date()
        except ValueError:
            continue
    return None


def _dates(x: Spot) -> list:
    from engines.sheets import units as U
    return [x.value] if isinstance(x.value, (date, datetime)) else [x.text[a:b] for a, b, *_ in U.dates(x.text)] + [x.text]


def _words(t: str) -> str:
    return " ".join("".join(c if c.isalnum() else " " for c in str(t).casefold()).split())


# ---- the places of a file -------------------------------------------------------------------------------------------------------------
def _spots(p: Path) -> list[Spot]:
    ext = p.suffix.lower()
    if ext in (".docx", ".pptx", ".pdf"):
        return _of_pages(p)
    if ext in (".xlsx", ".xlsm"):
        return _of_workbook(p)
    from engines.sheets import said as S
    from meshpool_harness.docread import decode_text
    text = decode_text(p.read_bytes())[:400_000]
    if ext in (".csv", ".tsv"):
        import csv
        import io
        from engines.sheets.book import _col
        first = text.partition("\n")[0]
        rows = list(csv.reader(io.StringIO(text, newline=""), delimiter="\t" if ext == ".tsv" else ";" if first.count(";") > first.count(",") else ","))
        return [Spot(f"{_col(c)}{r}", v, " ".join(x for x in (row[0], rows[0][c - 1] if r > 1 and c <= len(rows[0]) else "") if x and x != v), said=tuple(S.mentions(v)))
                for r, row in enumerate(rows, 1) for c, v in enumerate(row, 1) if v.strip()]
    return [Spot(f"line {i}", ln[a:b], said=tuple(S.mentions(ln[a:b]))) for i, ln in enumerate(text.splitlines(), 1) for a, b in S._sentences(ln)]


def _of_pages(p: Path) -> list[Spot]:
    from engines.sheets import said as S
    out = []
    for x in S.places(p):
        if x.table is not None:
            out.append(Spot(x.here, x.text, " ".join(t for t in (x.row, x.col) if t and t != x.text) or x.text, said=tuple(S.said_in(x))))
        else:
            out += [Spot(x.here, x.text[a:b], said=tuple(S.mentions(x.text[a:b]))) for a, b in S._sentences(x.text)]
    return out


def _of_workbook(p: Path) -> list[Spot]:
    from engines.sheets import said as S
    from engines.sheets.book import _col
    from meshpool_harness import xl_open
    from meshpool_harness.agent import sources as SRC
    out, figs = [], {(f["sheet"], f["cell"]): f for f in SRC.book_figures([p])}
    wb = xl_open.open_rows(p, data_only=True)
    try:
        for ws in wb.worksheets:
            for r, row in enumerate(ws.iter_rows(values_only=True, max_row=5000, max_col=80), 1):
                label = " ".join(v for v in row[:3] if isinstance(v, str))
                for c, v in enumerate(row, 1):
                    f = figs.get((ws.title, f"{_col(c)}{r}"))
                    if v in (None, "") and f is None or isinstance(v, bool):
                        continue
                    where = f"{ws.title} {_col(c)}{r}"
                    if isinstance(v, str) and S.value(v) is None:
                        out.append(Spot(where, v, label if label != v else "", v, tuple(S.mentions(v))))
                    elif isinstance(v, (date, datetime)):
                        out.append(Spot(where, v.strftime("%Y-%m-%d"), label, v))
                    elif f:
                        out.append(Spot(where, _shown(f), " ".join(x for x in (f["name"] or label, f["case"], f["date"]) if x), v, tuple(_figure(f))))
    finally:
        wb.close()
    return out


def _shown(f: dict) -> str:
    from engines.sheets import book as B
    return B.show(f)


def _figure(f: dict) -> list:
    """A cell of the book as a written figure, at its full precision."""
    from engines.sheets import said as S
    from engines.sheets import units as U
    v, unit = abs(float(f["value"])), f["unit"]
    shown = _shown(f)
    if unit == "%":
        return [S.Said(0, len(shown), shown, v * 100, 6, "%", .01)]
    if unit in ("x", "bps"):
        return [S.Said(0, len(shown), shown, v, 6, unit, 1.0 if unit == "x" else 1e-4)]
    if unit and U.money(unit):
        cur, scale = U.parts(unit)
        return [S.Said(0, len(shown), shown, v, 6, "money", float(scale), cur)]
    return [S.Said(0, len(shown), shown, v, 6, "num", 1.0)]
