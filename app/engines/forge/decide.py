"""A deck of one to three pages: one page for each decision, and nothing else on the way to it.

Such a deck has no cover, agenda, section number or closing page inside its limit. Each page says in its title what to do and why,
proves it with two or three numbered exhibits and puts the conditions, the price and the worst case beside them (decision_page.py,
exhibits.py). The pages are planned from the record of what was asked (record.py) and written in one go, by one writer who sees all
of them; what is wrong with them goes back to that writer in plain words.

    wanted(slides, sheet, intent, ...)   does this request get such pages?
    run(ask, brief, facts, ...)          build()'s result, or None: then the longer way takes over
    review(pages, ...)                   what is wrong with the pages, in words for their writer
"""
from __future__ import annotations

import ast
import contextlib
import contextvars
import json
import operator
import re
from pathlib import Path
from typing import NamedTuple

from engines.sheets import said as S, units as U

from . import amount as A, decision_page as D, exhibits as X, record as REC

MOST = 3                       # the longest deck that is all decision pages
ROUNDS = 2                     # how often the pages go back to their writer

LEFT_OPEN = """
What the files leave open:
- A heading says what stands under it. Where a page is to give causes or actions and the files give only what moved, the heading says what moved, and
  the cause that is missing goes in "ask": ["the question to put, about which figure, and who would know"]. The person gets these questions with the
  file. Never fill the place with a guess, and never with the same movement said again as if it were its cause.
- When the files hold an earlier report that this one continues, whatever that one announced, promised or left open gets its answer here. Where the
  files do not tell what became of it, that too goes in "ask".
- A figure that was corrected, so that it differs from the books or the file it came from, says so where it stands: what was corrected and by how much.
"""

SYSTEM = """You write the pages a decision is taken from, for a reader who has two minutes and will be asked to defend the decision
afterwards. You are the best person in the field the request is about: lending, equity, deals, planning, treasury, accounting, tax,
insurance, audit or any other part of finance.

Write {count}. {share}There is no cover, agenda, summary or closing page.

Each page:
- "title": one sentence of at most {words} words that says what to do and why, with the one or two figures that decide it. Not a topic and
  not a question. The same answer as in the record below, never a different one.
- "exhibits": two or three, each proving a part of the title that the others do not. Each has a "head", a sentence of at most 11 words
  that says what the exhibit shows, and a "unit" line that says what is measured, in what unit, over what time. The head has to hold for every
  figure under it: count them before you write "every", "all", "below" or "falls".
- "answers": for each decision the page carries, the one value its title gives, copied from the values listed with the decision: {{"d1": "decline"}}.
- "side": two or three short parts beside the exhibits, each {{"head", "lines"}} or {{"head", "terms": [["Margin", "4.25%"]]}}. They hold what the
  reader has to know before saying yes: the conditions, the price or terms, the limits, the worst case with its figure, and what would
  turn the answer round and when (the date, the figure it asks for then, the figure today), with what is done about it. An action says
  who does what by when, so that somebody who was not in the room understands it. At most 80 words together. Every condition, limit, fee and risk that matters is there, in few words.
- "source": where the figures come from, as a reader would look them up (a sheet, a report and its date). Never how the page was made.
- "notes": two to four sentences the presenter can say.

Every "value", "low" and "high" is a JSON number with a decimal point and nothing else (1250, 8.9, -4.6), and "in" says once for the exhibit what all of
them count in: "in": "€m", "%", "x", "bps", "days". One exhibit holds one unit and one scale; what counts in something else goes in an exhibit of its
own. A figure of the workbook is its name in place of the number: "value": "{{{{Cash!E9}}}}". A figure that is not known is left out, never written as words.

Pick each exhibit by what the reader has to compare:
{{"kind": "support", ...}}  a price, a loan or an offer against each thing that supports it.
    "rows": [{{"label": "Bank valuation", "low": 58, "high": 66}}], or "value" for one figure; "line": {{"label": "Loan", "value": 40}}, "in": "€m"
{{"kind": "cases", ...}}    the loss, the return or the lowest cash in each case. With probabilities when there are any.
    "rows": [{{"label": "Base case", "value": 12.1, "chance": 45}}], "line": {{"label": "Hurdle", "value": 10}}, "in": "%"
{{"kind": "path", ...}}     cash by week against its floor, coverage by year against its covenant, any figure over time against its limit.
    "rows": [{{"label": "2027", "value": 1.42}}], "line": {{"label": "Covenant", "value": 1.20}}, "in": "x"; "each": [one for each row] when the limit moves
{{"kind": "bridge", ...}}   from budget to actual, or from one value to another, by driver. The steps have to add up.
    "start": {{"label": "Budget", "value": 48.0}}, "steps": [{{"label": "Freight", "value": -4.6}}], "end": {{"label": "Forecast", "value": 41.5}}, "in": "€m"
{{"kind": "peers", ...}}    ours beside others like it. "rows": [{{"label", "value"}}], "mark": the label of our row
{{"kind": "flow", ...}}     who pays whom, when the structure is what has to be understood.
    "parties": [{{"name": "Tenants", "role": "six stores"}}], "payments": [{{"from": "Tenants", "to": "Borrower", "what": "€11.9m rent a year"}}]
{{"kind": "grid", ...}}     one result under two drivers. "across": {{"name": "Fee", "labels": []}}, "down": {{"name": "Margin", "labels": []}},
    "cells": [[one for each across label] for each down label], "hurdle": {{"label": "hurdle", "value": 10}}, "in": "%", "base": [row, column] from 0
{{"kind": "table", ...}}    a few rows to read across: options with their cost, steps with who and when. "columns": [], "rows": [[]], "mark": the row that matters
Add "good": "below" when a lower figure is the better one (a loss, a cost, a debt ratio).

Rules for the figures:
- Use only figures from the record, the workbook and the facts. A figure you work out goes in "worked": [{{"said": "1.7%", "from": "3% * 55%"}}].
- Refer to a figure of the workbook as {{{{its name}}}}, exactly as it is listed. It is put in with its unit.
- Say which figures are assumptions. A figure that rests on a choice says the choice in a few words where it stands, and the parts of the ratio
  the answer turns on are on the page or in the notes, with what each counts and leaves out. Leave the worst modelled case on the page that recommends.
- A row of years holds years: no average or total among them. One figure is a sentence, not a chart.
- The title, the exhibits and the words beside them agree to the last digit.
""" + LEFT_OPEN + """
Write short plain words in the language of the request ({lang}). No jargon where a plain word does. Explain an abbreviation the first time.
Return JSON only: {{"pages": [{{"decisions": ["d1"], "answers": {{}}, "title": "", "exhibits": [], "side": [], "source": "", "notes": "", "worked": [], "ask": []}}]}}"""


def wanted(slides: int, sh: dict | None, intent: dict | None, *, insert=False, start=None, fixed=None, named=False, plain=False) -> bool:
    """A short deck for somebody who has to decide. One whose pages the person named one by one, or that asks for no decision, is
    planned the longer way."""
    if insert or start or fixed or named or plain or not 1 <= slides <= MOST:
        return False
    return bool(REC.decisions(sh)) or (intent or {}).get("kind") == "decision" and bool((intent or {}).get("decision"))


def leading(slides: int, sh: dict | None) -> int:
    """How many pages of decisions open a deck longer than those above. 0 when nothing was asked to be decided."""
    ds = REC.decisions(sh)
    return min(len(ds), max(1, (slides - 1) // 2), 4) if ds and slides > MOST else 0


def _share(n: int, ds: list[dict]) -> str:
    if len(ds) == n:
        return "One page for each decision, in the order below. " if n > 1 else ""
    if len(ds) > n:
        return f"There are {len(ds)} decisions and {n} page{'s' if n > 1 else ''}: put those that hang together on one page. Every decision is answered in a title or beside the exhibits. "
    if ds:
        return "There are more pages than decisions: the first page carries the decision, and each other page the question its reader asks next, with its own answer in the title. "
    return "Each page carries one decision of its own. "


def _decisions_txt(ds: list[dict]) -> str:
    out = []
    for d in ds:
        ln = [f"- {d.get('id', '')}: {X.text(d.get('question'))}"]
        if X.text(d.get("answer")):
            ln.append(f"  Settled answer, to be carried as it is: {X.text(d['answer'])}")
        elif d.get("options"):
            ln.append("  Options: " + "; ".join(X.text(o) for o in d["options"]))
        if d.get("reasons"):
            ln.append("  Because: " + "; ".join(X.text(r) for r in d["reasons"]))
        if X.text(d.get("worst")):
            ln.append(f"  Worst case, which has to be on the page: {X.text(d['worst'])}")
        if d.get("first"):
            ln.append("  Before it happens: " + "; ".join(X.text(r) for r in d["first"]))
        ln.append("  Values: " + " | ".join(json.dumps(v, ensure_ascii=False) for v in allowed(d)) + (f". Settled: {json.dumps(d['value'], ensure_ascii=False)}" if d.get("value") else ""))
        out.append("\n".join(ln))
    return "\n".join(out)


VALUE = """You read decisions that were settled in work in finance, in whatever language they are written, and say for each which one value its answer comes to.
Take it from the list of that decision's values, copied letter for letter. "defer" is an answer that waits for something before it says yes or no; a yes with
conditions is still a yes. "other" is an answer that is none of the values. Return JSON only: {"values": {"d1": "..."}}"""


def allowed(d: dict) -> list[str]:
    """The values a decision can come to: the options the request gives, or yes and no; and that it waits."""
    own = [X.text(o) for o in d.get("options") or [] if X.text(o)]
    return list(dict.fromkeys([*(own if len(own) > 1 else ["approve", "decline"]), "defer", "other"]))


def _like(a, b) -> bool:
    return X.text(a).casefold() == X.text(b).casefold()


def valued(ds: list[dict], read=None, known: list | None = None) -> list[dict]:
    """The decisions, each settled one with the value its answer comes to: the option it names word for word, what an earlier build read, else what a
    reader says it is, else the option it begins with. No word is ever searched for inside an answer: "do not approve" holds "approve"."""
    out = [dict(d) for d in ds]
    before = {(X.text(k.get("question")), X.text(k.get("answer"))): k.get("value") for k in known or []}
    for d in out:
        d["value"] = next((v for v in allowed(d) if _like(v, d.get("value")) or _like(v, d.get("answer"))), None) or before.get((X.text(d.get("question")), X.text(d.get("answer"))))
    ask = [d for d in out if X.text(d.get("answer")) and not d["value"]]
    if ask and read:
        got = read("decided", VALUE, "\n".join(json.dumps({"id": d.get("id"), "question": d.get("question"), "answer": d["answer"], "values": allowed(d)}, ensure_ascii=False) for d in ask))
        got = got.get("values") if isinstance(got, dict) else None
        for d in ask:
            d["value"] = next((v for v in allowed(d) if isinstance(got, dict) and _like(v, got.get(str(d.get("id"))))), None)
    for d in ask:                                          # nobody could be asked: "Decline the loan" begins with one of its own options
        if not d["value"]:
            begins = [v for v in allowed(d)[:-2] if re.match(re.escape(v) + r"(?!\w)", X.text(d["answer"]), re.I)]
            d["value"] = max(begins, key=len) if begins else None
    return out


def _record_txt(sh: dict | None, ds: list[dict]) -> str:
    out = []
    if ds:
        out.append("DECISIONS\n" + _decisions_txt(ds))
    terms = [f"- {X.text(t.get('what'))}: {X.text(t.get('value'))}" for t in (sh or {}).get("terms") or [] if isinstance(t, dict)]
    if terms:
        out.append("TERMS GIVEN\n" + "\n".join(terms))
    took = [f"- {X.text(a.get('what'))}: {X.text(a.get('value'))} ({X.text(a.get('why'))})" for a in (sh or {}).get("assumed") or [] if isinstance(a, dict)]
    if took:
        out.append("ASSUMED, to be called an assumption where it is used\n" + "\n".join(took))
    reader = next((X.text(f.get("reader")) for f in (sh or {}).get("files") or [] if f.get("kind") == "deck" and f.get("reader")), "")
    if reader:
        out.append(f"READER\n{reader}")
    return "\n\n".join(out)


# ------------------------------------------------------------------------------------------------------- the figures
class Token(NamedTuple):
    raw: str                       # as it is written
    n: float
    places: int
    kind: str                      # "%", "x", "bps", "money", "num"
    scale: float = 1.0             # 1e6 of "\u20ac4.2m"
    cur: str = ""

    def worth(self) -> float:
        """In percent, in times, or in whole euros."""
        return self.n * (0.01 if self.kind == "bps" else self.scale if self.kind == "money" else 1)


def tokens(text) -> list[Token]:
    """Every figure in a text, as the figure book's reader finds them. A year, a date or a name with digits in it is none."""
    out = []
    for m in S.mentions(U.western(str(text or ""))):
        out.append(Token(m.text, m.n, m.places, m.kind, m.scale if m.kind == "money" else 1.0, m.cur))
    return out


def _token(n: float, places: int, unit: str) -> Token:
    """A figure an exhibit or the workbook holds as a number."""
    unit = str(unit or "")
    kind = unit if unit in ("%", "x", "bps") else "money" if U.money(unit) else "num"
    cur, scale = U.parts(unit) if kind == "money" else ("", 1.0)
    return Token(A.say(abs(n), places, unit if kind != "num" else ""), abs(n), places, kind, scale, cur)


def small(tok: Token) -> bool:
    """A count a reader can check on the page itself: two weeks, 3 cases, clause 14, 28 March."""
    return tok.kind == "num" and not tok.places and tok.n <= 31


def page_texts(p: dict) -> list[str]:
    out = [X.text(p.get("title"))]
    for part in p.get("side") or []:
        if isinstance(part, dict):
            out += [X.text(part.get("head")), *map(X.text, D._points(part)), *(" ".join(map(X.text, t)) for t in part.get("terms") or [] if isinstance(t, (list, tuple)))]
    return out


_NOT_SAID = ("kind", "head", "unit", "base", "good", "mark", "source", "in", "lang", "places", "decimals", "mark_unit", "asks")


def exhibit_texts(ex: dict) -> list[str]:
    out = [X.text(ex.get("head")), X.text(ex.get("unit"))]
    settled = "mark_unit" in ex

    def walk(v, k=""):
        if isinstance(v, dict):
            for key, x in v.items():
                if key not in _NOT_SAID:
                    walk(x, key)
        elif isinstance(v, list):
            for x in v:
                walk(x, k)
        elif v not in (None, "") and not isinstance(v, bool):
            out.append(f"{v:g}%" if settled and k == "chance" and isinstance(v, (int, float)) else X.show(ex, v) if settled and isinstance(v, (int, float)) else X.text(v))
    walk(ex)
    return out


def _numbers(ex: dict) -> list[float]:
    return X.figures(ex) if "mark_unit" in ex else []


def _said_in(ex: dict) -> list[tuple[Token, str]]:
    """(figure, where it stands) of an exhibit. What a chart holds as a number is never read back from the words it is written in."""
    if "mark_unit" not in ex:
        return [(t, w) for w in exhibit_texts(ex) for t in tokens(w)]
    words = [X.text(ex.get("head")), X.text(ex.get("unit"))] + [X.text(p.get("label")) for p in [*(ex.get("rows") or []), *(ex.get("steps") or []), *(ex.get(k) for k in ("start", "end", "line"))]
                                                                if isinstance(p, dict)] + [X.text(t) for k in ("across", "down") for t in (ex.get(k) or {}).get("labels") or []]
    return [(t, w) for w in words for t in tokens(w)] + [(_token(v, ex["decimals"], ex["in"]), f"{X.show(ex, v)} in {ex['head']}") for v in _numbers(ex)] \
        + [(_token(p["chance"], 1 if p["chance"] % 1 else 0, "%"), f"the probability of {p.get('label')}") for p in ex.get("rows") or [] if isinstance(p, dict) and isinstance(p.get("chance"), (int, float))]


def _on_page(p: dict, exs: list[dict]) -> list[tuple[Token, str]]:
    return [(t, w) for w in page_texts(p) for t in tokens(w)] + [x for e in exs for x in _said_in(e)]


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow}


def work_out(sum_: str) -> tuple[float | None, list[Token]]:
    """(the result of a sum such as "3% * 55%" or "(48.0 - 41.5) / 48.0", the figures in it). A percentage is a fraction, \u20ac4m four million."""
    t = U.western(str(sum_ or "")).replace("\u00d7", "*").replace("\u2212", "-").replace("\u00f7", "/")
    out, at, seen = "", 0, []
    for m in S.mentions(t):
        worth = m.n * m.scale if m.kind in ("%", "bps", "money") else m.n
        seen.append(Token(m.text, m.n, m.places, m.kind, m.scale if m.kind == "money" else 1.0, m.cur))
        out, at = out + t[at:m.start] + repr(worth), m.end
    rest = t[at:]
    loose = re.findall(r"\d+(?:\.\d+)?", re.sub(r"\d+\.\d+(?:e[-+]?\d+)?", "", out) + rest)          # what the reader takes for a year or a name is a figure in a sum
    seen += [Token(x, float(x), len(x.partition(".")[2]), "num") for x in loose if not 1900 <= float(x) <= 2100]

    def go(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return float(n.value)
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            a, b = go(n.left), go(n.right)
            if isinstance(n.op, ast.Pow) and (abs(b) > 60 or abs(a) > 1e6):
                raise ValueError("too large")
            return _OPS[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            return -go(n.operand) if isinstance(n.op, ast.USub) else go(n.operand)
        raise ValueError("not a sum")
    try:
        return go(ast.parse((out + rest).strip(), mode="eval").body), seen
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError, RecursionError, TypeError):
        return None, seen


_ANY = (1.0, 1e3, 1e6, 1e9)


def _is(k: Token, t: Token) -> bool:
    """Is t the figure k, written its own way? \u20ac1.2bn is \u20ac1,200m, and 1,200 in a chart in millions. A percentage is never an amount, and pounds are no euros."""
    half = 0.5 * 10 ** -t.places * 1.0001 * (0.01 if t.kind == "bps" else t.scale)
    share, times = ("%", "bps"), ("x",)
    for a in (share, times):
        if k.kind in a or t.kind in a:
            return (k.kind in a or k.kind == "num") and (t.kind in a or t.kind == "num") and abs(k.worth() - t.worth()) <= half
    if k.cur and t.cur and k.cur != t.cur:
        return False
    if k.scale > 1 and t.scale > 1:
        return abs(k.worth() - t.worth()) <= half
    return any(abs(k.worth() * s - t.worth()) <= half or abs(k.worth() / s - t.worth()) <= half for s in _ANY)


class Known:
    """The figures that may stand on a page and where each comes from: the request, a fact, the record or a cell of the workbook."""

    def __init__(self, texts=(), book: dict | None = None):
        self.vals: list[tuple[Token, str]] = []
        for f in (book or {}).get("figures") or []:
            src = str(f.get("id") or "workbook")
            if fig := REC.figure(str(f.get("id") or ""), {"figures": [f]}):
                self.put(_token(fig["n"], fig["places"], fig["unit"]), src)
            self.add(REC.written(f), src)
        for t in texts:
            self.add(*(t if isinstance(t, tuple) else (t,)))

    def put(self, tok: Token, source: str = "request") -> None:
        self.vals.append((tok._replace(n=abs(tok.n)), source))

    def add(self, text, source: str = "request") -> None:
        for t in tokens(text):
            self.put(t, source)
        for w in set(re.findall(r"(?<!\S)\d[\d.,]*\d(?!\S)", U.western(str(text or "")))):       # "Apr 4.1" in a pasted table: no date to whoever wrote it
            if (v := S.value(w)) is not None:
                self.put(Token(w, v, len(w.partition(".")[2]), "num"), source)

    def source(self, tok: Token) -> str | None:
        return next((src for k, src in self.vals if _is(k, tok)), None)

    def has(self, tok: Token) -> bool:
        return self.source(tok) is not None


def _sum_of(ex: dict) -> Token | None:
    """The one figure an exhibit adds up to: the gap a bridge explains, what cases with probabilities come to."""
    if ex.get("asks") or "mark_unit" not in ex:
        return None
    if ex.get("kind") == "bridge" and all((ex.get(k) or {}).get("value") is not None for k in ("start", "end")):
        return _token(ex["end"]["value"] - ex["start"]["value"], ex["decimals"], ex["in"])
    pts = [(r.get("value"), r.get("chance")) for r in ex.get("rows") or []] if ex.get("kind") == "cases" else []
    if not pts or any(not isinstance(v, (int, float)) or not isinstance(c, (int, float)) for v, c in pts) or not sum(c for _, c in pts):
        return None
    return _token(sum(v * c for v, c in pts) / sum(c for _, c in pts), ex["decimals"], ex["in"])


def _title_fits(title: str) -> bool:
    from . import client_frame as C, render as R
    f = C.frame()
    if not f:
        return R._title_size(title, R.RIGHT - R.LEFT) is not None
    return C._wraps(title, f["title"][2] - f["title"][0] - 0.2, max(C.TITLE_MIN, f["title_pt"] * 6 / 7), f["title_bold"]) <= 2


def review(pages: list[dict], n: int, ds: list[dict], known: Known | None, rtl: bool = False, words: int = 24, least: int | None = None) -> list[str]:
    """What is wrong with the pages, each in words for their writer. [] when they can go out. least: when n is the most there may be, the fewest."""
    out = []
    if not (least or n) <= len(pages) <= n:
        out.append(f"there are {len(pages)} pages and the limit is {n}: write {_count(n, least)}")
    on = {str(i) for p in pages for i in p.get("decisions") or []}
    if ds and (left := [d for d in ds if str(d.get("id")) not in on]):
        out.append("no page carries: " + "; ".join(X.text(d.get("question")) for d in left) + ". Say on which page it is answered (decisions)")
    from .common import is_rtl
    from . import render as R
    for i, p in enumerate(pages, 1):
        say = lambda m, _i=i: out.append(f"page {_i}: {m}")  # noqa: E731
        title = X.text(p.get("title"))
        if len(title.split()) < 6:
            say("its title is a topic; it has to say what to do and why, in one sentence")
        elif not _title_fits(title) or len(title.split()) > words and (words < 24 or not rtl):
            say(f"its title is {len(title.split())} words long and does not fit two lines: say it in at most {words} words, the action first")
        if bool(is_rtl(title)) != bool(rtl):
            say("it is not in the language of the request")
        mine = [d for d in ds if str(d.get("id")) in {str(x) for x in p.get("decisions") or []}]
        exs = [X.settle(e) for e in p.get("exhibits") or [] if isinstance(e, dict)]
        if not 2 <= len(exs) <= 3:
            say(f"it has {len(exs)} exhibit{'s' if len(exs) != 1 else ''}; two or three prove a decision")
        bad = False
        for k, e in enumerate(exs, 1):
            for m in X.faults(X.settle(e)):
                bad = True
                say(f"exhibit {k}: {m}")
        side = [s for s in p.get("side") or [] if isinstance(s, dict) and (D._points(s) or s.get("terms"))]
        if not side:
            say("nothing stands beside the exhibits: the conditions, the price or the worst case")
        if not X.text(p.get("source")):
            say("say where its figures come from (source)")
        if exs and not bad:
            out += [f"page {i}: {m}" for m in D.too_long(p)]
        out += [f"page {i}: {m}" for m in _figures(p, exs, known, mine)] if not bad else []
        for d in mine:
            out += [f"page {i}: {m}" for m in _carries(p, exs, d)]
    return out


def _carries(p: dict, exs: list[dict], d: dict) -> list[str]:
    """The settled answer's figures and those of the worst case have to be on the page."""
    here, out = Known(), []
    for t, _w in _on_page(p, exs):
        here.put(t)
    said = (p.get("answers") or {}).get(str(d.get("id"))) if isinstance(p.get("answers"), dict) else None
    if not any(_like(said, v) for v in allowed(d)):
        out.append(f"say which answer its title gives to \"{X.text(d.get('question'))}\" (answers): one of {', '.join(allowed(d))}")
    elif d.get("value") and not _like(said, d["value"]):
        out.append(f"its title answers \"{X.text(d.get('question'))}\" with \"{X.text(said)}\", and the decision is \"{d['value']}\" ({X.text(d.get('answer'))}). The title, the exhibits and the words beside them carry the decision as it was settled")
    for what, words in (("the answer settled for it", X.text(d.get("answer"))), ("its worst case", X.text(d.get("worst")))):
        gone = [t.raw for t in tokens(words) if not here.has(t) and not small(t)]
        if gone:
            out.append(f"{what} is \"{words}\", and {', '.join(gone)} {'is' if len(gone) == 1 else 'are'} not on the page")
    return out


def _with_worked(p: dict, exs: list[dict], known: Known) -> tuple[Known, list[str]]:
    """The known figures with those the page works out itself, and the sums that do not hold."""
    own, out = Known(), []
    own.vals = list(known.vals)
    for e in exs:
        if (t := _sum_of(e)) is not None:
            own.put(t, "the exhibit")
    for w in p.get("worked") or []:
        if not isinstance(w, dict):
            continue
        said, (got, parts) = tokens(w.get("said")), work_out(w.get("from"))
        if not said or got is None:
            continue
        if stray := [t.raw for t in parts if not own.has(t) and not small(t)]:
            out.append(f"{X.text(w.get('said'))} is worked out from {', '.join(stray)}, which is in no fact")
            continue
        t = said[0]
        worth = abs(got) * (100 if t.kind in ("%", "bps") else 1)
        if any(_is(Token("", worth, 9, k), t) for k in ({"bps": ("%",)}.get(t.kind, (t.kind,)))):
            own.put(t, f"worked out: {X.text(w.get('from'))}")
        else:
            out.append(f"{X.text(w.get('from'))} is {A.say(got * (100 if t.kind == '%' else 1) / t.scale, max(t.places, 1), '%' if t.kind == '%' else '')}, not {X.text(w.get('said'))}")
    return own, out


def traced(p: dict, known: Known) -> list[list[str]]:
    """[figure as it stands on the page, where it comes from] for every figure that has a source. One without is left out, and the
    deck's own check then says so."""
    from .common import numbers as number_tokens
    exs = [X.settle(e) for e in p["exhibits"]]
    own, _ = _with_worked(p, exs, known)
    digits = lambda t: re.sub(r"\D", "", t)                # noqa: E731
    out: dict = {}
    for t, words in _on_page(p, exs):
        if src := own.source(t):
            for raw, _v, _u in number_tokens(words):
                if digits(raw) and digits(raw) == digits(t.raw):
                    out.setdefault(raw, src)
            out.setdefault(t.raw, src)
    return [list(x) for x in out.items()]


def _figures(p: dict, exs: list[dict], known: Known | None, ds: list[dict] = ()) -> list[str]:
    out, shown = [], Known(page_texts(p)[1:] + [X.text(d.get("answer")) for d in ds])       # a term of the decision itself needs no second place
    for e in exs:
        for t, _w in _said_in(e):
            shown.put(t)
        if (t := _sum_of(e)) is not None:
            shown.put(t)
    lost = [t.raw for t in tokens(p.get("title")) if not shown.has(t) and not small(t)]
    if lost:
        out.append(f"its title says {', '.join(lost)}, and nothing on the page shows it")
    if known is None:
        return out
    own, wrong = _with_worked(p, exs, known)
    out += wrong
    seen: dict = {}
    for t, words in _on_page(p, exs):
        if not own.has(t) and not small(t):
            seen.setdefault(t.raw, words)
    if seen:
        out.append("these figures are in no fact, workbook or request: " + "; ".join(f"{k} (in \"{t[:60]}\")" for k, t in list(seen.items())[:8])
                   + ". Use the figure that is there, show how it is worked out (worked), or leave it out")
    return out


# --------------------------------------------------------------------------------------------------------- the pages
def _known(brief: str, facts: list, record: str, bk: dict | None, asked: str = "", before=None) -> Known:
    return Known([*((str(f.get("text")), str(f.get("id"))) for f in facts if isinstance(f, dict)), (brief, "request"), (record, "record"), (asked, "request"),
                  (json.dumps(before, ensure_ascii=False) if before else "", "the pages before")], bk)


def _drawn_from(ex, bk: dict | None, used: list):
    """An exhibit whose figures are taken from the workbook as they stand in it, not read again from the words they are written in."""
    if isinstance(ex, dict):
        return {k: _drawn_from(v, bk, used) if k not in ("head", "unit", "label", "name", "source", "columns", "labels") else v for k, v in ex.items()}
    if isinstance(ex, list):
        return [_drawn_from(v, bk, used) for v in ex]
    if (m := REC.REF.fullmatch(ex.strip()) if isinstance(ex, str) else None) and (fig := REC.figure(m.group(1), bk)):
        used.append({"id": fig["id"], "text": REC.written(fig)})
        return {"n": fig["n"], "unit": fig["unit"], "places": fig["places"]}
    return ex


def filled(pages: list[dict], bk: dict | None) -> tuple[list[dict], list[dict], list[str]]:
    """(the pages with the figures of the workbook in them and every exhibit settled, the figures used, the names nobody knows)."""
    out, used, unknown = [], [], []
    for p in pages:
        exs = [_drawn_from(e, bk, used) if isinstance(e, dict) and e.get("kind") in (*X.CHARTS, "grid") else e for e in p["exhibits"]]
        q, u, n = REC.fill_all(dict(p, exhibits=exs), bk)
        out.append(dict(q, exhibits=[X.settle(e) for e in q["exhibits"] if isinstance(e, dict)]))
        used += u
        unknown += n
    return out, used, unknown


def _pages(got) -> list[dict]:
    ps = got.get("pages") if isinstance(got, dict) else got
    return [p for p in ps or [] if isinstance(p, dict) and p.get("title") and isinstance(p.get("exhibits"), list)] if isinstance(ps, list) else []


def _count(n: int, least: int | None = None) -> str:
    return f"at most {n} pages, as few as the decisions need" if least and least < n else f"exactly {n} page{'' if n == 1 else 's'}"


def _tongue(sh: dict | None, brief: str = "") -> str:
    """The language the pages are written in: the record's, else the one its letters show, else "" for nobody knows."""
    from .common import is_rtl
    lang = next((f.get("lang") for f in (sh or {}).get("files") or [] if f.get("kind") == "deck" and f.get("lang")), "") or (sh or {}).get("lang") or ""
    return str(lang).lower()[:2] or ("ar" if is_rtl(X.text(brief.split("\n--- ", 1)[0])) else "")


def plan(ask, brief: str, facts: list, n: int, sh: dict | None = None, bk: dict | None = None, intent: dict | None = None,
         asked: str = "", before: list | None = None, within: int = 0, words: int = 24, frame=None, ds: list | None = None, back: tuple | None = None) -> tuple[list[dict], list[str], list[dict], int]:
    """(pages, what is still wrong with them, the figures used, calls). ask(system, user, most) -> the model's JSON.
    frame(): the page the slides are drawn on, a person's own template when there is one: the words are measured against its room.
    asked, before: what the person wants changed, and the pages as they are. within: the length of the deck these pages open.
    ds: the decisions with their values (valued). back: (pages that were drawn, what is wrong with them): they go back to their writer once."""
    lang = _tongue(sh, brief)
    rtl = lang in ("ar", "fa", "ur", "he")
    ds = REC.decisions(sh) if ds is None else ds
    least = 1 if REC.fewest(sh, "deck", n) < n and not within and not before else n
    fact_txt = "\n".join(f"{f.get('id')}: {f.get('text')}" for f in facts if isinstance(f, dict))
    system = SYSTEM.format(count=_count(n, least), words=words, share=(_share(n, ds) if least == n else "") + (f"They open a deck of {within} slides: the slides after them hold the detail, so these hold what decides. " if within else ""), lang=lang or "as it is written")
    record = _record_txt(sh, ds)
    if not ds and (intent or {}).get("decision"):
        record = "DECISIONS\n- " + X.text(intent["decision"]) + (f"\n  The question: {X.text(intent.get('question'))}" if intent.get("question") else "")
    figs = REC.figures_txt(bk)
    user = "\n\n".join(t for t in (f"REQUEST\n{brief[:24000]}", record, f"FIGURES OF THE WORKBOOK\n{figs}" if figs else "", f"FACTS\n{fact_txt[:40000]}" if fact_txt else "",
                                   f"THE PAGES AS THEY ARE\n{json.dumps(before, ensure_ascii=False)}\n\nWHAT HAS TO CHANGE\n{asked}\nPlan the pages again for it. What it does not touch stays word for word." if before else "") if t)
    known = _known(brief, facts, record, bk, asked, before)

    def returned(pages, wrong):
        return user + "\n\nYOUR PAGES\n" + json.dumps({"pages": pages}, ensure_ascii=False) + "\n\nWHAT IS WRONG WITH THEM\n" + "\n".join(f"- {w}" for w in wrong[:20]) \
            + "\n\nReturn all the pages again, whole, with this put right and the rest unchanged."
    best: tuple | None = None
    calls, said = 0, returned([_kept(p) for p in back[0]], back[1]) if back else user
    with A.speaks(lang):
        for _ in range(1 if back else ROUNDS + 1):
            got = ask(system, said, 9000)
            calls += 1
            pages, used, unknown = filled(_pages(got), bk)
            if not pages:
                if best is None and calls <= 1:
                    continue
                break
            wrong = [f"{{{{{u}}}}} is not in the workbook; the names are listed above" for u in dict.fromkeys(unknown)]
            with (frame or D.on_page)():
                wrong += review(pages, n, ds, known, rtl, words, least)
            if best is None or len(wrong) <= len(best[1]):
                best = (pages, wrong, used)
            if not wrong:
                break
            said = returned(_pages(got), wrong)
    return (*best, calls) if best else ([], ["no page was written"], [], calls)


def _kept(p: dict) -> dict:
    return dict(p, exhibits=[_plain(X.settle(e)) for e in p["exhibits"]])


def asks(*holders) -> list[str]:
    """What the pages, or a plan, ask of the person: what no file says."""
    return list(dict.fromkeys(t for h in holders if isinstance(h, dict) for q in (h["ask"] if isinstance(h.get("ask"), list) else [h.get("ask")]) if (t := X.text(q))))


def _with_rounding(said: str, tables: list[dict]) -> str:
    line = A.word("rounded") if any(X.rounded(t) for t in tables) else ""
    return " ".join(t for t in (said + ("." if said and said[-1] not in ".!?\u061f" else ""), line) if t) if line and line not in said else said


def say_rounding(sl: list[dict], lang: str = "en") -> None:
    """A slide whose table misses its own sum by the last digit says so in a footnote; decision pages do it beside their source."""
    with A.speaks(lang):
        line = A.word("rounded")
        for s in sl:
            t = s.get("table") if isinstance(s, dict) and s.get("archetype") != "decision" else None
            if not line or not isinstance(t, dict) or not isinstance(t.get("rows"), list):
                continue
            rows = [[c.get("text") if isinstance(c, dict) else c for c in r] for r in t["rows"] if isinstance(r, (list, tuple))]
            notes = s.get("footnotes") if isinstance(s.get("footnotes"), list) else []
            if line not in notes and X.rounded({"kind": "table", "rows": rows}):
                s["footnotes"] = [*notes, line]


def slides(pages: list[dict], rtl: bool = False) -> list[dict]:
    """The pages as the renderer takes them. Exhibits are numbered through the deck."""
    out, no = [], 1
    for i, p in enumerate(pages, 1):
        exs = D.order([X.settle(e) for e in p["exhibits"]])
        out.append({"node": str(i), "archetype": "decision", "title": X.text(p["title"]), "exhibits": [_plain(e) for e in exs], "side": [{**{k: v for k, v in x.items() if k != "points"}, "lines": D._points(x),
                    **({"terms": [[X.cell(c, A.lang()) for c in t] for t in x["terms"] if isinstance(t, (list, tuple))]} if isinstance(x.get("terms"), list) else {})} for x in p.get("side") or [] if isinstance(x, dict)],
                    "source": {"text": _with_rounding(X.text(p.get("source")), exs)}, "notes": X.text(p.get("notes")), "first": no, "decisions": p.get("decisions") or [], "answers": p.get("answers") or {}, **({"lang": lang} if (lang := A.lang()) not in ("", "en") else {})})
        no += len(exs)
    return out


def _plain(ex: dict) -> dict:
    """An exhibit as it is kept: its figures as numbers, in "in", with their decimals, so that nothing has to be read from words again."""
    out = {k: v for k, v in ex.items() if k not in ("mark_unit", "asks", "decimals") and v not in (None, "", [])}
    if "decimals" in ex:
        out["places"] = ex["decimals"]
    if out.get("lang") == "en":
        out.pop("lang")
    return out


def lead(ask, brief: str, facts: list, k: int, within: int, folder=None, intent=None, words: int = 24, frame=None, read=None) -> dict | None:
    """The pages that open a longer deck: {"slides", "left", "calls", "used", "pages"}, or None when they could not be written."""
    sh, bk = REC.sheet(folder), REC.book(folder)
    ds = valued(REC.decisions(sh), read)
    with A.speaks(_tongue(sh, brief)):
        pages, wrong, used, calls = plan(ask, brief, facts, k, sh, bk, intent, within=within, words=words, frame=frame, ds=ds)
        pages, wrong = _fit_to_draw(pages, wrong, frame)
        if len(pages) != k:
            return None
        known = _known(brief, facts, _record_txt(sh, ds), bk)
        sl = slides(pages)
        for i, (s, p) in enumerate(zip(sl, pages), 1):
            s.update(node=f"D{i}", traced=traced(p, known), section="", fixed=True)
    return {"slides": sl, "left": wrong, "calls": calls, "used": used, "pages": [_kept(p) for p in pages], "brief": brief[:24000], **settings(sh, within, ds)}


def proof(ask, x: dict, brief: str, facts: list, within: int, folder=None, intent=None, words: int = 24, frame=None) -> dict | None:
    """One more page of a longer deck that proves its point with these exhibits, held to the same review. None: the usual writer takes it."""
    sh, bk = REC.sheet(folder), REC.book(folder)
    want = (f"\n\nTHE ONE PAGE TO WRITE\nIt stands after the pages of the decisions. Its point: {X.text(x.get('title'))}\nWhat it has to show: {X.text(x.get('needs'))}\n"
            + "\n".join(f"- {X.text(d)}" for d in x.get("dashes") or []))
    with A.speaks(_tongue(sh, brief)):
        pages, wrong, _used, calls = plan(ask, brief + want, facts, 1, {**(sh or {}), "decisions": []}, bk, intent, within=within, words=words, frame=frame)
        pages, wrong = _fit_to_draw(pages, wrong, frame)
        if len(pages) != 1:
            return None
        s = slides(pages)[0]
        s.update(node=x.get("node"), section=x.get("section") or "", fixed=True, traced=traced(pages[0], _known(brief, facts, _record_txt(sh, REC.decisions(sh)), bk)))
    return {"slide": s, "left": wrong, "calls": calls, "ask": asks(pages[0])}


def number_exhibits(sl: list[dict]) -> None:
    """The exhibits of a deck are numbered in the order they are read."""
    no = 1
    for s in sl:
        if s.get("archetype") == "decision":
            s["first"] = no
            no += len(s["exhibits"])


def lead_txt(sl: list[dict], sh: dict | None) -> str:
    """What the planner of the other slides has to know: what is decided, and what the opening pages already show."""
    out = ["\n\nTHE DECISIONS THIS DECK IS FOR. The deck starts from them; every other slide answers a question their reader asks next, or it does not belong:",
           _decisions_txt(REC.decisions(sh))]
    if sl:
        out.append("These pages are written already and stand right after the cover. They are not among the slides you plan. Never plan an executive summary, and never "
                   "repeat an exhibit they show:")
        out += [f"- {s['title']} (it shows: " + "; ".join(X.text(e.get("head")) for e in s["exhibits"]) + ")" for s in sl]
    out.append("A slide that proves its point with figures takes the archetype \"decision\": two or three numbered exhibits with what the reader must know beside them. "
               "It can show a price against what supports it, the loss or the return in each case with its probability, a path against its floor or covenant, a bridge "
               "by driver, who pays whom, one result under two drivers, or a short table. Never draw one percentage as a chart, or two amounts and their ratio as bars: "
               "one figure is a sentence.")
    out.append("Never give another answer than the one settled above, and never leave out its worst case, a condition, a limit or a fee.")
    return "\n".join(out)


def add_left(left: dict, sl: list[dict], lead_: dict) -> None:
    """What is still wrong with the pages that open a longer deck, at their place in it, beside what the deck's checks say of them."""
    at = [n for n, s in enumerate(sl, 1) if s.get("archetype") == "decision"]
    for n in at:
        if n in left and not (kept := [m for m in left[n] if _stands({"rule": (re.search(r"\bP\d+\b", m) or [""])[0], "message": m}, [sl[n - 1]])]):
            del left[n]
        elif n in left:
            left[n] = kept
    more = {node: k for k, node in enumerate(s.get("node") for s in sl if s.get("archetype") == "decision")}
    said = list(lead_.get("left") or []) + [re.sub(r"^page \d+", f"page {more[node] + 1}", w) for node, ws in (lead_.get("proofs") or {}).items() if node in more for w in ws]
    for w in said:
        m = re.match(r"page (\d+): (.*)", w, re.S)
        i = int(m.group(1)) - 1 if m else 0
        if i < len(at):
            left.setdefault(at[i], []).append(f"[{'P13' if _UNSOURCED.search(w) else 'P10'}] " + (m.group(2) if m else w))


def fitted(pages: list[dict], wrong: list[str], frame=None) -> tuple[list[dict], list[str]]:
    """The last resort for a page its writer left too full: one of three exhibits goes, so nothing lies over anything else. The one whose
    leaving costs the page least goes, the conditions and the worst case never do, and what is said of the pages says so."""
    out, said = [], [w for w in wrong if not re.search(r"needs [\d.]+ in and has|needs more columns|has room for about", w)]
    for i, p in enumerate(pages, 1):
        with (frame or D.on_page)():
            tight = lambda q: [m for m in D.too_long(q) if re.search(" in and has |more columns|has room for about", m)]  # noqa: E731
            if tight(p) and len(p["exhibits"]) == 3:
                fewer = [dict(p, exhibits=p["exhibits"][:k] + p["exhibits"][k + 1:]) for k in (2, 1, 0)]     # the first exhibit is the strongest: on a tie the last goes
                best = min(fewer, key=lambda q: (len(tight(q)), len(_figures(q, [X.settle(e) for e in q["exhibits"]], None))))
                gone = next(e for e in p["exhibits"] if e not in best["exhibits"])
                said.append(f"page {i}: there was no room for the exhibit \"{X.text(gone.get('head'))}\"; it was left out")
                p = best
            said += [f"page {i}: {m}" for m in tight(p)]
        out.append(p)
    return out, said


_TOO_MANY = "exhibits; two or three prove a decision"


def drawable(pages: list[dict], said: list | None = None) -> list[dict]:
    """The pages without the exhibits that cannot be drawn; each that goes is named in `said` with its reason. A page left with fewer than two
    exhibits is none."""
    out = []
    for i, p in enumerate(pages, 1):
        exs = [e for e in p["exhibits"] if isinstance(e, dict)]
        bad = [(e, X.faults(X.settle(e))) for e in exs]
        keep = [e for e, f in bad if not f]
        if len(keep) < 2:
            continue
        for e, why in [(e, f[0]) for e, f in bad if f] + [(e, "a page has room for three") for e in keep[3:]]:
            if said is not None:
                said.append(f"page {i}: the exhibit \"{X.text(e.get('head'))}\" was left out: {why}")
        out.append(dict(p, exhibits=keep[:3]))
    return out


def _fit_to_draw(pages: list[dict], wrong: list[str], frame=None) -> tuple[list[dict], list[str]]:
    gone: list[str] = []
    out = drawable(pages, gone)
    named = {w.split(":", 1)[0] for w in gone}
    wrong = [w for w in wrong if "(answers): one of" not in w]          # a note between the writer and this code, nothing for the person
    few = {f"page {i}:" for i, p in enumerate(out, 1) if len(p["exhibits"]) <= 3}
    wrong = [w for w in wrong if not (_TOO_MANY in w and w[:w.find(":") + 1] in few)]         # put right by leaving one out, which is named
    return fitted(out, [w for w in wrong if not (re.match(r"page \d+: exhibit \d+:", w) and w.split(":", 1)[0] in named)] + gone, frame)


def settings(sh: dict | None, n: int, ds: list | None = None) -> dict:
    """What the pages were planned from: another limit or another answer means another plan (due())."""
    return {"limit": n, "decisions": [{k: d.get(k) for k in ("id", "question", "answer", "worst", "value")} for d in (REC.decisions(sh) if ds is None else ds)]}


AGAIN: contextvars.ContextVar = contextvars.ContextVar("plan_again", default=None)      # {"asked", "before"} while a deck is planned again


@contextlib.contextmanager
def again(asked: str, before: list | None):
    """The next build() plans the pages of an earlier deck again: what it does not have to change stays as it was."""
    t = AGAIN.set({"asked": asked, "before": before} if before else None)
    try:
        yield
    finally:
        AGAIN.reset(t)


def planned(run_dir) -> dict:
    """What the pages of a built deck were planned from (decided.json), {} for a deck without such pages."""
    try:
        got = json.loads((Path(run_dir) / "decided.json").read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def due(run_dir, sl: list, sh: dict | None) -> dict | None:
    """Does the record ask for other pages than a deck was planned from? {"slides", "why", "before", "pages", "sure"}, or None: an ordinary change.
    sure: the limit or a decision is another one now, which is a new plan. A shorter limit is never the old pages with some taken out.
    Not sure: only the person's words can say whether they want a new version (touch.read), and until they do the deck stays as it is.
    pages: the only ones that carry a decision that changed; the others are left as they are in the file."""
    was, lim = planned(run_dir), REC.limit(sh, "deck")
    n = int(lim[0]) if lim and lim[1] in ("slide", "page", "") and lim[2] else 0
    now = settings(sh, 0)["decisions"]
    if n and len(sl) != n and (len(sl) > n or was.get("limit")) and int(was.get("limit") or 0) != n:
        return {"slides": n, "why": f"the length asked for is {n} slide{'s' if n != 1 else ''} and the deck has {len(sl)}", "before": None, "pages": [], "sure": bool(was.get("limit"))}
    old = was.get("decisions") or []
    key = lambda d: (X.text(d.get("question")), X.text(d.get("answer")))               # noqa: E731
    if was and now and [key(d) for d in now] != [key(d) for d in old]:
        same = [X.text(d.get("question")) for d in now] == [X.text(d.get("question")) for d in old]
        moved = {str(d.get("id")) for d, o in zip(now, old) if key(d) != key(o)}
        on = [i for i, p in enumerate(was.get("pages") or [], 1) if isinstance(p, dict) and moved & {str(x) for x in p.get("decisions") or []}]
        return {"slides": len(sl), "why": "a decision it carries has changed", "before": was.get("pages") if same else None, "pages": on if same else [], "sure": True}
    if was and sl and all(isinstance(s, dict) and s.get("archetype") == "decision" for s in sl):
        return {"slides": len(sl), "why": "", "before": was.get("pages"), "pages": [], "sure": False}
    return None


def keep_pages(run_dir, new_dir, pages: list[int]) -> None:
    """The plan of a deck of which only these pages are new: the others are the ones it had."""
    for name in ("decided.json", "slides.json"):
        try:
            old, new = (json.loads((Path(d) / name).read_text(encoding="utf-8")) for d in (run_dir, new_dir))
            a, b = (old["pages"], new["pages"]) if name == "decided.json" else (old, new)
            if len(a) == len(b):
                b[:] = [y if i in pages else x for i, (x, y) in enumerate(zip(a, b), 1)]
                (Path(new_dir) / name).write_text(json.dumps(new, indent=1, ensure_ascii=False), encoding="utf-8")
        except (OSError, ValueError, KeyError, TypeError):
            return


def brief_again(run_dir, task: str, hand: str = "") -> str:
    """The request a deck is planned again from: its own, what is asked now, what the person changed by hand, and the facts its figures came from."""
    was = X.text(planned(run_dir).get("brief")) and planned(run_dir)["brief"]
    try:
        facts = json.loads((Path(run_dir) / "facts.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        facts = []
    known = "\n".join(f"- {f['text']}" for f in facts if isinstance(f, dict) and str(f.get("text") or "").strip())
    return "\n\n".join(t for t in (task, f"What the person changed by hand in the deck since. It is theirs: keep it, word for word, unless the request changes it:\n{hand}" if hand else "",
                                   f"What was asked at first:\n{was}" if was else "", f"The facts the deck rests on:\n{known[:20000]}" if known else "") if t)


def _one_label(f: dict, sl: list[dict]) -> bool:
    """A label said to overlap itself: an Arabic word whose letters come from two typefaces is read back from the page in pieces."""
    pairs = re.findall(r"'([^']*)' x '([^']*)'", str(f.get("message")))
    labels = [X.text(r.get("label")) for s in sl for e in s["exhibits"] for r in [*(e.get("rows") or []), *(e.get("steps") or [])] if isinstance(r, dict)]
    return bool(pairs) and all(any(all(w in lab for w in (a + " " + b).split()) for lab in labels) for a, b in pairs)


def _stands(f: dict, sl: list[dict]) -> bool:
    """A finding of the deck's checks that holds for these pages. Theirs read a page as one chart with its text: here every
    figure is held against all the exhibits of its page (review), and a list of terms is no column of one measure."""
    return f.get("kind") != "text_chart_mismatch" and not (f.get("rule") == "P39" and "'Terms " in str(f.get("message"))) \
        and not ("overlap each other" in str(f.get("message")) and _one_label(f, sl))


_UNSOURCED = re.compile(r"in no fact|is not in the workbook|is worked out from")


def facts_of(pages: list[dict]) -> str:
    """What code can say for certain of each chart, for whoever judges its heading: which figures are over and under the line, the highest, the
    lowest and the way it goes. What the heading claims is read by a reader, in any language."""
    out, no = [], 1
    for i, p in enumerate(pages, 1):
        for a in (p.get("answers") or {}).items() if isinstance(p.get("answers"), dict) else ():
            out.append(f"[slide {i}] its writer says that its title answers {a[0]} with \"{a[1]}\"")
        for e in D.order([X.settle(e) for e in p["exhibits"]]):
            if e["kind"] in X.CHARTS and e["kind"] != "bridge" and e["rows"]:
                end = lambda r, k: r[k] if r.get(k) is not None else r.get("value")        # noqa: E731
                rows, line = e["rows"], e.get("line") or {}
                each = line.get("each") or [line.get("value")] * len(rows)
                ln = [f"[slide {i}] exhibit {no} \"{e['head']}\""]
                if any(v is not None for v in each):
                    for word, hit in (("over", [r for r, v in zip(rows, each) if v is not None and end(r, "low") > v]), ("under", [r for r, v in zip(rows, each) if v is not None and end(r, "high") < v])):
                        ln.append(f"{word} the line \"{line.get('label')}\": {len(hit)} of {len(rows)}" + (f" ({', '.join(r['label'] for r in hit)})" if hit else ""))
                high, low = max(rows, key=lambda r: end(r, "high")), min(rows, key=lambda r: end(r, "low"))
                ln += [f"highest: {high['label']} {X.show(e, end(high, 'high'))}", f"lowest: {low['label']} {X.show(e, end(low, 'low'))}"]
                if e["kind"] == "path":
                    v = [r["value"] for r in rows]
                    ups, downs = sum(b > a for a, b in zip(v, v[1:])), sum(b < a for a, b in zip(v, v[1:]))
                    ln.append(f"from {X.show(e, v[0])} to {X.show(e, v[-1])}: up in {ups} steps, down in {downs}, the same in {len(v) - 1 - ups - downs}")
                out.append("; ".join(ln))
            elif e["kind"] == "bridge":
                steps = e["steps"]
                out.append(f"[slide {i}] exhibit {no} \"{e['head']}\"; from {X.show(e, e['start']['value'])} to {X.show(e, e['end']['value'])}; largest step: "
                           + (lambda r: f"{r['label']} {X.show(e, r['value'], plus=True)}")(max(steps, key=lambda r: abs(r["value"]))))
            no += 1
    return "\n".join(out)


def judged(read, path, pages: list[dict], sh: dict | None, ds: list[dict]) -> dict | None:
    """What a reader who did not write the pages finds wrong with them, against the settled decisions and the figures of their charts
    (engines/review/together.py). None: nobody read them."""
    from engines.review import together as T
    if read is None:
        return None
    facts = facts_of(pages)

    def ask(system, user):
        got = read("read", system, f"{user}\n\n=== worked out from the charts and the answers, by code: these are right ===\n{facts}")
        return json.dumps(got, ensure_ascii=False) if isinstance(got, dict) else ""
    return T.read(ask, [path], "", None, dict(sh or {}, decisions=ds))


def _moved(old: list[dict], new: list[dict], wrong: list[str]) -> list[str]:
    """Figures that came or went on a page though nobody objected to them."""
    said, out = " ".join(wrong), []
    for i, (a, b) in enumerate(zip(old, new), 1):
        was, now = ([t for t, _w in _on_page(p, [X.settle(e) for e in p["exhibits"]]) if not small(t)] for p in (a, b))
        out += [f"page {i}: {t.raw}" for xs, ys in ((was, now), (now, was)) for t in xs if not any(_is(k, t) or _is(t, k) for k in ys) and t.raw not in said]
    return list(dict.fromkeys(out))


def _page_no(w: str) -> int | None:
    m = re.match(r"(?:page|slide) (\d+)\b", w)
    return int(m.group(1)) if m else None


def run(ask, brief: str, facts: list, out: Path, n: int, render, check=None, folder=None, intent=None, asked: str = "", before=None, words: int = 24, frame=None, read=None) -> dict | None:
    """render(slides, path) -> the renderer's result; check(path, nodes, result) -> what the deck's own checks say (validate_pptx).
    read(what, system, user) -> the JSON of a reader who did not write the pages, or None; what is "decided" or "read".
    Whatever a check or the reader finds on the finished pages goes back to their writer once; what is left is in "unresolved", for the person.
    Returns build()'s result, or None when no page came of it."""
    sh, bk = REC.sheet(folder), REC.book(folder)
    if not before and (more := AGAIN.get()):
        asked, before = more["asked"], more["before"]
    ds = valued(REC.decisions(sh), read)
    least = REC.fewest(sh, "deck", n)
    path = out / "deck.pptx"
    known = _known(brief, facts, _record_txt(sh, ds), bk, asked, before)

    def drawn(pages, wrong) -> dict:
        sl = slides(pages)
        for s, p in zip(sl, pages):
            s["traced"] = traced(p, known)
        res = render(sl, str(path))
        qa = {"rules": {}, "failures": [], "not_checked": []}
        if check:
            qa = dict(check(str(path), [{"id": s["node"], "title": s["title"]} for s in sl], res))
            qa["failures"] = [f for f in qa.get("failures") or [] if _stands(f, sl)]
            failed = {f["rule"] for f in qa["failures"] if f.get("status", "fail") == "fail"}
            qa["rules"] = {k: "pass" if v == "fail" and k not in failed else v for k, v in (qa.get("rules") or {}).items()}
        seen = [f"{f'page {f['slide']}: ' if f.get('slide') else ''}{X.text(f.get('message'))}" for f in qa["failures"] if f.get("status", "fail") == "fail"]
        return {"slides": sl, "pages": pages, "wrong": wrong, "qa": qa, "seen": list(dict.fromkeys(seen + [str(e) for e in res.get("errors") or []]))}

    def told(found: dict | None) -> list[str]:
        return [f"{f['where'] + ': ' if f.get('where') else ''}{X.text(f['message'])}" for fs in (found or {}).values() for f in fs]
    with A.speaks(_tongue(sh, brief)):
        pages, wrong, used, calls = plan(ask, brief, facts, n, sh, bk, intent, asked, before, words=words, frame=frame, ds=ds)
        planned_ = len(pages)
        pages, wrong = _fit_to_draw(pages, wrong, frame)
        if not pages or len(pages) != planned_ or not least <= planned_ <= n:
            return None
        got = drawn(pages, wrong)
        found = judged(read, path, pages, sh, ds)
        objected = got["seen"] + told(found)
        if objected:
            again_, wrong2, used2, more_calls = plan(ask, brief, facts, n, sh, bk, intent, asked, before, words=words, frame=frame, ds=ds, back=(pages, objected))
            calls += more_calls
            new, wrong2 = _fit_to_draw(again_, wrong2, frame)
            named = {_page_no(w) for w in objected}
            if len(new) == len(again_) == len(pages) and None not in named:      # a page nobody objected to stays as it was
                new = [b if i in named else a for i, (a, b) in enumerate(zip(pages, new), 1)]
            if len(new) == len(again_) == len(pages) and len(wrong2) <= len(wrong) and not _moved(pages, new, objected):
                first, better = got, drawn(new, wrong2)
                still = {}
                if found:
                    from engines.review import together as T
                    still = T.still([path], found)
                if len(better["seen"]) + len(told(still)) < len(objected):
                    got, found, used = better, still, used2
                else:
                    got = drawn(first["pages"], first["wrong"])
    sl, pages, qa = got["slides"], got["pages"], got["qa"]
    left = got["wrong"] + told(found)
    from engines.forge.validate_pptx import unchecked_list
    qa["not_checked"] = [tuple(x) for x in unchecked_list(qa.get("failures") or [])]        # (what, why), as engine.checked_phrase tells it
    if found is None:
        qa["not_checked"].append(("whether each heading says what its chart shows", "nobody but their writer has read the pages"))
    if open_ := [X.text(d.get("question")) for d in ds if X.text(d.get("answer")) and not d.get("value")]:
        qa["not_checked"].append((f"whether the title gives the answer that was settled ({'; '.join(open_)})", "the answer names none of its options"))
    (out / "slides.json").write_text(json.dumps(sl, indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "storyline.json").write_text(json.dumps({"governing_thought": sl[0]["title"], "slides": [{k: s[k] for k in ("node", "archetype", "title")} for s in sl]},
                                                   indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "facts.json").write_text(json.dumps(facts, indent=1))
    (out / "decided.json").write_text(json.dumps({**settings(sh, n, ds), "brief": brief[:24000], "used": used, "pages": [_kept(p) for p in pages], "left": left + got["seen"]},
                                                 indent=1, ensure_ascii=False), encoding="utf-8")
    for w in left:                                         # a figure without a source is that, whatever else the page has wrong with it
        rule = "P13" if _UNSOURCED.search(w) else "P10"
        qa["failures"].append({"rule": rule, "kind": "decision_page", "status": "fail", "slide": _page_no(w), "message": w})
        qa["rules"][rule] = "fail"
    (out / "qa.json").write_text(json.dumps(qa, indent=1, default=str), encoding="utf-8")
    by: dict = {}
    for w in left + got["seen"]:
        m = re.match(r"(?:page|slide) (\d+)\b[^:]*:\s*(.*)", w, re.S)
        by.setdefault(m.group(1) if m else "1", []).append(m.group(2) if m else w)
    return {"pptx": str(path), "calls": calls, "rounds": max(0, calls - 1), "rules": qa["rules"], "density": None, "not_checked": qa.get("not_checked") or [], "unresolved": by, "review": None,
            "panel": None, "trace": None, "quality": None, "slides": len(sl), "design": None, "illustrative": [], "illustrative_some": [], "sizing": None,
            "source_files": bool(bk), "web_sources": any("http" in str(f.get("text") or "") for f in facts if isinstance(f, dict)), "content_failed": [],
            "mode": "decision", "asks": asks(*pages)}
