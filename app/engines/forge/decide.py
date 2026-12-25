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

from . import decision_page as D, exhibits as X, record as REC

MOST = 3                       # the longest deck that is all decision pages
ROUNDS = 2                     # how often the pages go back to their writer

SYSTEM = """You write the pages a decision is taken from, for a reader who has two minutes and will be asked to defend the decision
afterwards. You are the best person in the field the request is about: lending, equity, deals, planning, treasury, accounting, tax,
insurance, audit or any other part of finance.

Write exactly {n} page{s}. {share}There is no cover, agenda, summary or closing page.

Each page:
- "title": one sentence of at most {words} words that says what to do and why, with the one or two figures that decide it. Not a topic and
  not a question. The same answer as in the record below, never a different one.
- "exhibits": two or three, each proving a part of the title that the others do not. Each has a "head", a sentence of at most 11 words
  that says what the exhibit shows, and a "unit" line that says what is measured, in what unit, over what time.
- "side": two or three short parts beside the exhibits, each {{"head", "lines"}} or {{"head", "terms": [["Margin", "4.25%"]]}}. They hold what the
  reader has to know before saying yes: the conditions, the price or terms, the limits, the worst case with its figure, what would
  change the answer. At most 80 words together. Every condition, limit, fee and risk that matters is there, in few words.
- "source": where the figures come from, as a reader would look them up (a sheet, a report and its date). Never how the page was made.
- "notes": two to four sentences the presenter can say.

Pick each exhibit by what the reader has to compare:
{{"kind": "support", ...}}  a price, a loan or an offer against each thing that supports it.
    "rows": [{{"label": "Bank valuation", "low": 58, "high": 66}}], or "value" for one figure; "line": {{"label": "Loan", "value": 40}}
{{"kind": "cases", ...}}    the loss, the return or the lowest cash in each case. With probabilities when there are any.
    "rows": [{{"label": "Base case", "value": "12.1%", "chance": 45}}], "line": {{"label": "Hurdle", "value": "10%"}}
{{"kind": "path", ...}}     cash by week against its floor, coverage by year against its covenant, any figure over time against its limit.
    "rows": [{{"label": "2027", "value": "1.42x"}}], "line": {{"label": "Covenant", "value": "1.20x"}}; "each": [one for each row] when the limit moves
{{"kind": "bridge", ...}}   from budget to actual, or from one value to another, by driver. The steps have to add up.
    "start": {{"label": "Budget", "value": 48.0}}, "steps": [{{"label": "Freight", "value": -4.6}}], "end": {{"label": "Forecast", "value": 41.5}}
{{"kind": "peers", ...}}    ours beside others like it. "rows": [{{"label", "value"}}], "mark": the label of our row
{{"kind": "flow", ...}}     who pays whom, when the structure is what has to be understood.
    "parties": [{{"name": "Tenants", "role": "six stores"}}], "payments": [{{"from": "Tenants", "to": "Borrower", "what": "€11.9m rent a year"}}]
{{"kind": "grid", ...}}     one result under two drivers. "across": {{"name": "Fee", "labels": []}}, "down": {{"name": "Margin", "labels": []}},
    "cells": [[one for each across label] for each down label], "hurdle": {{"label": "hurdle", "value": "10%"}}, "base": [row, column] from 0
{{"kind": "table", ...}}    a few rows to read across: options with their cost, steps with who and when. "columns": [], "rows": [[]], "mark": the row that matters
Add "good": "below" when a lower figure is the better one (a loss, a cost, a debt ratio).

Rules for the figures:
- Use only figures from the record, the workbook and the facts. A figure you work out goes in "worked": [{{"said": "1.7%", "from": "3% * 55%"}}].
- Refer to a figure of the workbook as {{{{its name}}}}, exactly as it is listed. It is put in with its unit.
- Say which figures are assumptions. Leave the worst modelled case on the page that recommends.
- A row of years holds years: no average or total among them. One figure is a sentence, not a chart.
- The title, the exhibits and the words beside them agree to the last digit.

Write short plain words in the language of the request ({lang}). No jargon where a plain word does. Explain an abbreviation the first time.
Return JSON only: {{"pages": [{{"decisions": ["d1"], "title": "", "exhibits": [], "side": [], "source": "", "notes": "", "worked": []}}]}}"""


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
        out.append("\n".join(ln))
    return "\n".join(out)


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
_TOKEN = re.compile(r"(?<![\w.,])[-\u2212+]?[^\w\s.,;:()\[\]{}'\"\u2019%/|]{0,3}\s?(\d[\d,\u066c]*(?:[.\u066b]\d+)?)")
_SCALE = re.compile(r"^\s?(?:(%|\u066a|per ?cent\b)|(x|\u00d7)(?!\w)|(bps?|basis points?)\b|(bn|billion|\u0645\u0644\u064a\u0627\u0631)|(mm?|million|\u0645\u0644\u064a\u0648\u0646|\u0645\u0644\u0627\u064a\u064a\u0646)(?!\w)|(k|thousand|\u0623\u0644\u0641)(?!\w))", re.I)


def tokens(text: str) -> list[tuple[str, float, int, str]]:
    """(as written, value, decimals, kind) of every figure in a text. A year, a date or a name with digits in it is none."""
    out = []
    t = str(text or "").translate(X._EASTERN).replace("\u066c", ",")
    for m in _TOKEN.finditer(t):
        raw = m.group(1).rstrip(",.")
        after, before = t[m.start(1) + len(raw):], t[:m.start(1)]
        sc = _SCALE.match(after)
        kind = next((k for k, g in zip(("%", "x", "bp", "bn", "m", "k"), sc.groups()) if g), "") if sc else ""
        v = float(raw.replace(",", ""))
        dec = len(raw.split(".")[1]) if "." in raw else 0
        if not kind and re.match(r"[-\u2013/]?[A-Za-z]", after):
            continue                                       # 13-week, 3Q, 2nd: part of a word
        if not kind and not dec and "," not in raw and 1900 <= v <= 2100 and not re.search(r"[$\u20ac\u00a3]\s?$", before):
            continue
        out.append((raw, v, dec, kind))
    return out


def small(tok, text_before: str = "") -> bool:
    """A count a reader can check on the page itself: two weeks, 3 cases, clause 14, 28 March."""
    _raw, v, dec, kind = tok
    return not kind and not dec and v <= 31


def page_texts(p: dict) -> list[str]:
    out = [X.text(p.get("title"))]
    for part in p.get("side") or []:
        if isinstance(part, dict):
            out += [X.text(part.get("head")), *map(X.text, D._points(part)), *(" ".join(map(X.text, t)) for t in part.get("terms") or [] if isinstance(t, (list, tuple)))]
    return out


def exhibit_texts(ex: dict) -> list[str]:
    out = [X.text(ex.get("head")), X.text(ex.get("unit"))]

    def walk(v):
        if isinstance(v, dict):
            for k, x in v.items():
                if k not in ("kind", "head", "unit", "base", "good", "mark", "source"):
                    walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
        elif v not in (None, "") and not isinstance(v, bool):
            out.append(X.text(v))
    walk(ex)
    return out


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow}


def work_out(sum_: str) -> tuple[float | None, list[tuple]]:
    """(the result of a sum such as "3% * 55%" or "(48.0 - 41.5) / 48.0", the figures in it)."""
    t = str(sum_ or "").translate(X._EASTERN).replace("\u00d7", "*").replace("\u2212", "-").replace("\u00f7", "/")
    seen = tokens(t)
    t = re.sub(r"(?<=\d),(?=\d{3})", "", re.sub(r"[$\u20ac\u00a3]", "", t))
    t = re.sub(r"(\d(?:[\d.]*\d)?)\s*%", r"(\1/100)", t)
    t = re.sub(r"(\d)\s*(?:x|bn|mm?|k|billion|million|thousand)\b", r"\1", t)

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
        return go(ast.parse(t.strip(), mode="eval").body), seen
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError, RecursionError):
        return None, seen


class Known:
    """The figures that may stand on a page and where each comes from: the request, a fact, the record or a cell of the workbook."""

    def __init__(self, texts=(), book: dict | None = None):
        self.vals: dict[float, str] = {}
        for f in (book or {}).get("figures") or []:
            if isinstance(f.get("value"), (int, float)):
                self.vals.setdefault(abs(float(f["value"])), str(f.get("id") or "workbook"))
            self.add(REC.written(f), str(f.get("id") or "workbook"))
        for t in texts:
            self.add(*(t if isinstance(t, tuple) else (t,)))

    def add(self, text, source: str = "request") -> None:
        for _r, v, _d, _k in tokens(text):
            self.vals.setdefault(abs(v), source)

    def source(self, v: float, dec: int, kind: str) -> str | None:
        half = 0.5 * 10 ** -dec * 1.0001
        scales = (1, 100, 0.01) if kind in ("%", "bp") else (1, 1e-3, 1e-6, 1e-9, 1e3, 1e6)
        return next((src for k, src in self.vals.items() for s in scales if abs(k * s - v) <= half), None)

    def has(self, tok) -> bool:
        return self.source(*tok[1:]) is not None


def _sum_of(ex: dict) -> float | None:
    """The one figure an exhibit adds up to: the gap a bridge explains, what cases with probabilities come to."""
    if ex.get("kind") == "bridge":
        a, b = (X.number((ex.get(k) or {}).get("value"))[0] if isinstance(ex.get(k), dict) else None for k in ("start", "end"))
        return b - a if a is not None and b is not None else None
    if ex.get("kind") != "cases":
        return None
    pts = [(X.number(r.get("value"))[0], X.number(r.get("chance"))[0]) for r in ex.get("rows") or [] if isinstance(r, dict)]
    if not pts or any(v is None or c is None for v, c in pts):
        return None
    total = sum(c for _, c in pts)
    return sum(v * c for v, c in pts) / total if total else None


def _title_fits(title: str) -> bool:
    from . import client_frame as C, render as R
    f = C.frame()
    if not f:
        return R._title_size(title, R.RIGHT - R.LEFT) is not None
    return C._wraps(title, f["title"][2] - f["title"][0] - 0.2, max(C.TITLE_MIN, f["title_pt"] * 6 / 7), f["title_bold"]) <= 2


def review(pages: list[dict], n: int, ds: list[dict], known: Known | None, rtl: bool = False, words: int = 24) -> list[str]:
    """What is wrong with the pages, each in words for their writer. [] when they can go out."""
    out = []
    if len(pages) != n:
        out.append(f"there are {len(pages)} pages and the limit is {n}: write exactly {n}")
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
        exs = [e for e in p.get("exhibits") or [] if isinstance(e, dict)]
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
        out += [f"page {i}: {m}" for m in _figures(p, exs, known)] if not bad else []
        for d in ds:
            if str(d.get("id")) in {str(x) for x in p.get("decisions") or []}:
                out += [f"page {i}: {m}" for m in _carries(p, exs, d)]
    return out


def _carries(p: dict, exs: list[dict], d: dict) -> list[str]:
    """The settled answer's figures and those of the worst case have to be on the page."""
    here = Known(page_texts(p) + [t for e in exs for t in exhibit_texts(e)])
    out = []
    for what, words in (("the answer settled for it", X.text(d.get("answer"))), ("its worst case", X.text(d.get("worst")))):
        gone = [t[0] for t in tokens(words) if not here.has(t) and not small(t)]
        if gone:
            out.append(f"{what} is \"{words}\", and {', '.join(gone)} {'is' if len(gone) == 1 else 'are'} not on the page")
    return out


def _with_worked(p: dict, exs: list[dict], known: Known) -> tuple[Known, list[str]]:
    """The known figures with those the page works out itself, and the sums that do not hold."""
    own, out = Known(), []
    own.vals = dict(known.vals)
    for e in exs:
        if (v := _sum_of(e)) is not None:
            own.vals.setdefault(abs(v), "the exhibit")
    for w in p.get("worked") or []:
        if not isinstance(w, dict):
            continue
        said, (got, parts) = tokens(w.get("said")), work_out(w.get("from"))
        if not said or got is None:
            continue
        if stray := [t[0] for t in parts if not own.has(t) and not small(t)]:
            out.append(f"{X.text(w.get('said'))} is worked out from {', '.join(stray)}, which is in no fact")
            continue
        _raw, v, dec, kind = said[0]
        if abs(abs(got) * (100 if kind == "%" else 1) - v) <= 0.5 * 10 ** -dec * 1.01:
            own.vals.setdefault(v, f"worked out: {X.text(w.get('from'))}")
        else:
            out.append(f"{X.text(w.get('from'))} is {got * (100 if kind == '%' else 1):,.{max(dec, 1)}f}{'%' if kind == '%' else ''}, not {X.text(w.get('said'))}")
    return own, out


def traced(p: dict, known: Known) -> list[list[str]]:
    """[figure as it stands on the page, where it comes from] for every figure that has a source. One without is left out, and the
    deck's own check then says so."""
    from .common import numbers as number_tokens
    exs = [X.settle(e) for e in p["exhibits"]]
    own, _ = _with_worked(p, exs, known)
    out: dict = {}
    for t in page_texts(p) + [x for e in exs for x in exhibit_texts(e)]:
        for tok in tokens(t):
            src = own.source(*tok[1:])
            for raw, _v, _u in number_tokens(t) if src else ():
                if own.has(tok) and any(ch.isdigit() for ch in raw) and tokens(raw) and tokens(raw)[0][1:3] == tok[1:3]:
                    out.setdefault(raw, src)
    return [list(x) for x in out.items()]


def _figures(p: dict, exs: list[dict], known: Known | None) -> list[str]:
    out = []
    shown = Known([t for e in exs for t in exhibit_texts(e)] + page_texts(p)[1:])
    for e in exs:
        if (v := _sum_of(e)) is not None:
            shown.vals.setdefault(abs(v), "the exhibit")
    lost = [t[0] for t in tokens(p.get("title")) if not shown.has(t) and not small(t)]
    if lost:
        out.append(f"its title says {', '.join(lost)}, and nothing on the page shows it")
    if known is None:
        return out
    own, wrong = _with_worked(p, exs, known)
    out += wrong
    seen: dict = {}
    for t in page_texts(p) + [x for e in exs for x in exhibit_texts(e)]:
        for tok in tokens(t):
            if not own.has(tok) and not small(tok):
                seen.setdefault(tok[0], t)
    if seen:
        out.append("these figures are in no fact, workbook or request: " + "; ".join(f"{k} (in \"{t[:60]}\")" for k, t in list(seen.items())[:8])
                   + ". Use the figure that is there, show how it is worked out (worked), or leave it out")
    return out


# --------------------------------------------------------------------------------------------------------- the pages
def _known(brief: str, facts: list, record: str, bk: dict | None, asked: str = "", before=None) -> Known:
    return Known([*((str(f.get("text")), str(f.get("id"))) for f in facts if isinstance(f, dict)), (brief, "request"), (record, "record"), (asked, "request"),
                  (json.dumps(before, ensure_ascii=False) if before else "", "the pages before")], bk)


def _pages(got) -> list[dict]:
    ps = got.get("pages") if isinstance(got, dict) else got
    return [p for p in ps or [] if isinstance(p, dict) and p.get("title") and isinstance(p.get("exhibits"), list)] if isinstance(ps, list) else []


def plan(ask, brief: str, facts: list, n: int, sh: dict | None = None, bk: dict | None = None, intent: dict | None = None,
         asked: str = "", before: list | None = None, within: int = 0, words: int = 24, frame=None) -> tuple[list[dict], list[str], list[dict], int]:
    """(pages, what is still wrong with them, the figures used, calls). ask(system, user, most) -> the model's JSON.
    frame(): the page the slides are drawn on, a person's own template when there is one: the words are measured against its room.
    asked, before: what the person wants changed, and the pages as they are. within: the length of the deck these pages open."""
    from .common import is_rtl
    rtl = is_rtl(X.text(brief.split("\n--- ", 1)[0]))
    lang = next((f.get("lang") for f in (sh or {}).get("files") or [] if f.get("kind") == "deck" and f.get("lang")), "")
    if lang:
        rtl = str(lang).lower()[:2] in ("ar", "fa", "ur", "he")
    ds = REC.decisions(sh)
    fact_txt = "\n".join(f"{f.get('id')}: {f.get('text')}" for f in facts if isinstance(f, dict))
    system = SYSTEM.format(n=n, words=words, s="" if n == 1 else "s", share=_share(n, ds) + (f"They open a deck of {within} slides: the slides after them hold the detail, so these hold what decides. " if within else ""), lang=lang or ("Arabic" if rtl else "as it is written"))
    record = _record_txt(sh, ds)
    if not ds and (intent or {}).get("decision"):
        record = "DECISIONS\n- " + X.text(intent["decision"]) + (f"\n  The question: {X.text(intent.get('question'))}" if intent.get("question") else "")
    figs = REC.figures_txt(bk)
    user = "\n\n".join(t for t in (f"REQUEST\n{brief[:24000]}", record, f"FIGURES OF THE WORKBOOK\n{figs}" if figs else "", f"FACTS\n{fact_txt[:40000]}" if fact_txt else "",
                                   f"THE PAGES AS THEY ARE\n{json.dumps(before, ensure_ascii=False)}\n\nWHAT HAS TO CHANGE\n{asked}\nPlan the pages again for it. What it does not touch stays word for word." if before else "") if t)
    known = _known(brief, facts, record, bk, asked, before)
    best: tuple | None = None
    calls, said = 0, user
    for _ in range(ROUNDS + 1):
        got = ask(system, said, 9000)
        calls += 1
        pages, used, unknown = REC.fill_all(_pages(got), bk)
        if not pages:
            if best is None and calls <= 1:
                continue
            break
        wrong = [f"{{{{{u}}}}} is not in the workbook; the names are listed above" for u in dict.fromkeys(unknown)]
        with (frame or D.on_page)():
            wrong += review(pages, n, ds, known, rtl, words)
        if best is None or len(wrong) <= len(best[1]):
            best = (pages, wrong, used)
        if not wrong:
            break
        said = user + "\n\nYOUR PAGES\n" + json.dumps({"pages": _pages(got)}, ensure_ascii=False) + "\n\nWHAT IS WRONG WITH THEM\n" + "\n".join(f"- {w}" for w in wrong[:20]) \
            + "\n\nReturn all the pages again, whole, with this put right and the rest unchanged."
    return (*best, calls) if best else ([], ["no page was written"], [], calls)


def slides(pages: list[dict], rtl: bool = False) -> list[dict]:
    """The pages as the renderer takes them. Exhibits are numbered through the deck."""
    out, no = [], 1
    for i, p in enumerate(pages, 1):
        exs = D.order([X.settle(e) for e in p["exhibits"]])
        out.append({"node": str(i), "archetype": "decision", "title": X.text(p["title"]), "exhibits": [_plain(e) for e in exs], "side": [{**{k: v for k, v in x.items() if k != "points"}, "lines": D._points(x)} for x in p.get("side") or [] if isinstance(x, dict)],
                    "source": {"text": X.text(p.get("source"))}, "notes": X.text(p.get("notes")), "first": no, "decisions": p.get("decisions") or []})
        no += len(exs)
    return out


def _plain(ex: dict) -> dict:
    """An exhibit without what settle() worked out: what is kept can be settled again."""
    def go(v):
        if isinstance(v, dict):
            u = v.get("_valueu") or v.get("_highu") or ""
            return {k: (X.show({"decimals": v.get(f"_{k}d", 0), "mark_unit": u}, x) if u and k in ("value", "low", "high") and isinstance(x, float) else go(x))
                    for k, x in v.items() if not str(k).startswith("_") and k not in ("mark_unit", "decimals")}
        return [go(x) for x in v] if isinstance(v, list) else v
    return {k: v for k, v in go(ex).items() if v not in (None, "", [])}


def lead(ask, brief: str, facts: list, k: int, within: int, folder=None, intent=None, words: int = 24, frame=None) -> dict | None:
    """The pages that open a longer deck: {"slides", "left", "calls", "used", "pages"}, or None when they could not be written."""
    sh, bk = REC.sheet(folder), REC.book(folder)
    pages, wrong, used, calls = plan(ask, brief, facts, k, sh, bk, intent, within=within, words=words, frame=frame)
    pages, wrong = fitted(drawable(pages), wrong, frame)
    if len(pages) != k:
        return None
    known = _known(brief, facts, _record_txt(sh, REC.decisions(sh)), bk)
    sl = slides(pages)
    for i, (s, p) in enumerate(zip(sl, pages), 1):
        s.update(node=f"D{i}", traced=traced(p, known), section="", fixed=True)
    return {"slides": sl, "left": wrong, "calls": calls, "used": used, "pages": pages, "brief": brief[:24000], **settings(sh, within)}


def proof(ask, x: dict, brief: str, facts: list, within: int, folder=None, intent=None, words: int = 24, frame=None) -> dict | None:
    """One more page of a longer deck that proves its point with these exhibits, held to the same review. None: the usual writer takes it."""
    sh, bk = REC.sheet(folder), REC.book(folder)
    want = (f"\n\nTHE ONE PAGE TO WRITE\nIt stands after the pages of the decisions. Its point: {X.text(x.get('title'))}\nWhat it has to show: {X.text(x.get('needs'))}\n"
            + "\n".join(f"- {X.text(d)}" for d in x.get("dashes") or []))
    pages, wrong, _used, calls = plan(ask, brief + want, facts, 1, {**(sh or {}), "decisions": []}, bk, intent, within=within, words=words, frame=frame)
    pages, wrong = fitted(drawable(pages), wrong, frame)
    if len(pages) != 1:
        return None
    s = slides(pages)[0]
    s.update(node=x.get("node"), section=x.get("section") or "", fixed=True, traced=traced(pages[0], _known(brief, facts, _record_txt(sh, REC.decisions(sh)), bk)))
    return {"slide": s, "left": wrong, "calls": calls}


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
    out, said = [], [w for w in wrong if not re.search(r"needs [\d.]+ in and has|needs more columns", w)]
    for i, p in enumerate(pages, 1):
        with (frame or D.on_page)():
            tight = lambda q: [m for m in D.too_long(q) if " in and has " in m or "more columns" in m]  # noqa: E731
            if tight(p) and len(p["exhibits"]) == 3:
                fewer = [dict(p, exhibits=p["exhibits"][:k] + p["exhibits"][k + 1:]) for k in (2, 1, 0)]     # the first exhibit is the strongest: on a tie the last goes
                best = min(fewer, key=lambda q: (len(tight(q)), len(_figures(q, [X.settle(e) for e in q["exhibits"]], None))))
                gone = next(e for e in p["exhibits"] if e not in best["exhibits"])
                said.append(f"page {i}: there was no room for the exhibit \"{X.text(gone.get('head'))}\"; it was left out")
                p = best
            said += [f"page {i}: {m}" for m in tight(p)]
        out.append(p)
    return out, said


def drawable(pages: list[dict]) -> list[dict]:
    """The pages without the exhibits that cannot be drawn. A page left with fewer than two is none."""
    out = []
    for p in pages:
        exs = [e for e in p["exhibits"] if isinstance(e, dict) and not X.faults(X.settle(e))]
        if len(exs) >= 2:
            out.append(dict(p, exhibits=exs[:3]))
    return out


def settings(sh: dict | None, n: int) -> dict:
    """What the pages were planned from: another limit or another answer means another plan (changed())."""
    return {"limit": n, "decisions": [{k: d.get(k) for k in ("id", "question", "answer", "worst")} for d in REC.decisions(sh)]}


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
    """Does the record now ask for other pages than a deck was planned from? {"slides", "why", "before"}, or None: an ordinary change.
    A shorter limit or another decision is a new plan, never the old pages with some taken out."""
    was, lim = planned(run_dir), REC.limit(sh, "deck")
    n = int(lim[0]) if lim and lim[1] in ("slide", "page", "") and lim[2] else 0
    now = settings(sh, 0)["decisions"]
    if n and (len(sl) > n or was.get("limit") and int(was["limit"]) != n and len(sl) != n):
        return {"slides": n, "why": f"the length asked for is {n} slide{'s' if n != 1 else ''} and the deck has {len(sl)}", "before": None}
    key = lambda ds: [(X.text(d.get("question")), X.text(d.get("answer"))) for d in ds]               # noqa: E731
    if was and now and key(now) != key(was.get("decisions") or []):
        same = [X.text(d.get("question")) for d in now] == [X.text(d.get("question")) for d in was.get("decisions") or []]
        return {"slides": len(sl), "why": "a decision it carries has changed", "before": was.get("pages") if same else None}
    if was and sl and all(isinstance(s, dict) and s.get("archetype") == "decision" for s in sl):
        return {"slides": len(sl), "why": "", "before": was.get("pages")}       # its pages are planned as a whole, for a small change too
    return None


def brief_again(run_dir, task: str) -> str:
    """The request a deck is planned again from: its own, what is asked now, and the facts its figures came from."""
    was = X.text(planned(run_dir).get("brief")) and planned(run_dir)["brief"]
    try:
        facts = json.loads((Path(run_dir) / "facts.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        facts = []
    known = "\n".join(f"- {f['text']}" for f in facts if isinstance(f, dict) and str(f.get("text") or "").strip())
    return "\n\n".join(t for t in (task, f"What was asked at first:\n{was}" if was else "", f"The facts the deck rests on:\n{known[:20000]}" if known else "") if t)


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


def run(ask, brief: str, facts: list, out: Path, n: int, render, check=None, folder=None, intent=None, asked: str = "", before=None, words: int = 24, frame=None) -> dict | None:
    """render(slides, path) -> the renderer's result; check(path, nodes, result) -> what the deck's own checks say (validate_pptx).
    Returns build()'s result, or None when no page came of it."""
    sh, bk = REC.sheet(folder), REC.book(folder)
    if not before and (more := AGAIN.get()):
        asked, before = more["asked"], more["before"]
    pages, wrong, used, calls = plan(ask, brief, facts, n, sh, bk, intent, asked, before, words=words, frame=frame)
    pages, wrong = fitted(drawable(pages), wrong, frame)
    if len(pages) != n:
        return None
    sl = slides(pages)
    known = _known(brief, facts, _record_txt(sh, REC.decisions(sh)), bk, asked, before)
    for s, p in zip(sl, pages):
        s["traced"] = traced(p, known)
    path = out / "deck.pptx"
    res = render(sl, str(path))
    (out / "slides.json").write_text(json.dumps(sl, indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "storyline.json").write_text(json.dumps({"governing_thought": sl[0]["title"], "slides": [{k: s[k] for k in ("node", "archetype", "title")} for s in sl]},
                                                   indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "facts.json").write_text(json.dumps(facts, indent=1))
    (out / "decided.json").write_text(json.dumps({**settings(sh, n), "brief": brief[:24000], "used": used, "pages": pages, "left": wrong}, indent=1, ensure_ascii=False), encoding="utf-8")
    left = wrong + [str(e) for e in res.get("errors") or []]
    qa = {"rules": {}, "failures": [], "not_checked": []}
    if check:
        qa = dict(check(str(path), [{"id": s["node"], "title": s["title"]} for s in sl], res))
        qa["failures"] = [f for f in qa.get("failures") or [] if _stands(f, sl)]
        failed = {f["rule"] for f in qa["failures"] if f.get("status", "fail") == "fail"}
        qa["rules"] = {k: "pass" if v == "fail" and k not in failed else v for k, v in (qa.get("rules") or {}).items()}
    for w in left:                                         # a figure without a source is that, whatever else the page has wrong with it
        rule = "P13" if _UNSOURCED.search(w) else "P10"
        m = re.match(r"(?:page|slide) (\d+)", w)
        qa["failures"].append({"rule": rule, "kind": "decision_page", "status": "fail", "slide": int(m.group(1)) if m else None, "message": w})
        qa["rules"][rule] = "fail"
    (out / "qa.json").write_text(json.dumps(qa, indent=1, default=str), encoding="utf-8")
    by: dict = {}
    for w in left:
        m = re.match(r"(?:page|slide) (\d+)\b[^:]*:\s*(.*)", w, re.S)
        by.setdefault(m.group(1) if m else "1", []).append(m.group(2) if m else w)
    return {"pptx": str(path), "calls": calls, "rounds": max(0, calls - 1), "rules": qa["rules"], "density": None, "not_checked": qa.get("not_checked") or [], "unresolved": by, "review": None,
            "panel": None, "trace": None, "quality": None, "slides": len(sl), "design": None, "illustrative": [], "illustrative_some": [], "sizing": None,
            "source_files": bool(bk), "web_sources": any("http" in str(f.get("text") or "") for f in facts if isinstance(f, dict)), "content_failed": [],
            "mode": "decision"}
