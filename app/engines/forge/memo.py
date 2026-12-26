"""A memo that carries decisions: what is looked at in the text its writer hands in. (What the writer is told before the first word
stands in the memo skill.)

    faults(markdown, sheet, ...)          what a busy reader would miss, in plain words; [] when it is good to send
    weight(markdown)                      [(heading, words)] of its sections, the longest first

Nothing here cuts a word. A memo over its limit is written again by its writer, who is told where the length is and what may not go.
"""
from __future__ import annotations

import re

from . import decide as DEC, doc_exhibits as DX, exhibits as X, record as REC

SHAPE = ('A chart is a fenced ```exhibits block with a JSON list of one exhibit, or two that stand side by side: {"kind": "path" (periods against a floor or covenant), "cases" '
         '(a result by case), "support" (a price against ranges, rows with "low" and "high"), "bridge" ("start", "steps", "end") or "peers", "head": the finding, "unit", '
         '"rows": [{"label", "value"}], "line": {"label", "value"}, "good": "below" when lower is better, "source"}. Every value is a JSON number (8.9), "in" says once what '
         'they count in ("%", "x", "\u20acm"), and "lang" is the language of the memo in two letters')

_ABBR = re.compile(r"(?<![\w&/.-])([A-Z]{3,6})s?(?![\w&/-])")
_WORDS = re.compile(r"[^\W_][\w'\u2019.,%-]*")


def _plain(md: str) -> str:
    return DX.FENCE.sub("\n", md)


def _sections(md: str) -> list[tuple[int, str, str]]:
    """(level, heading, its text) of each section; what stands before the first heading comes with level 0."""
    out, level, head, body, fence = [], 0, "", [], False
    for ln in md.splitlines():
        fence ^= ln.lstrip().startswith("```")
        m = None if fence else re.match(r"(#{1,4})\s+(.*?)\s*#*\s*$", ln)
        if m:
            out.append((level, head, "\n".join(body)))
            level, head, body = len(m.group(1)), re.sub(r"[*_`]", "", m.group(2)), []
        else:
            body.append(ln)
    out.append((level, head, "\n".join(body)))
    return [s for s in out if s[1] or s[2].strip()]


def _tables(text: str) -> list[list[list[str]]]:
    from meshpool_harness import mdblocks as M
    return [b.rows for b in M.read(_plain(text))[0] if b.kind == "table"]


def weight(md: str) -> list[tuple[str, int]]:
    return sorted(((h or "the opening", len(_WORDS.findall(_plain(t)))) for _l, h, t in _sections(md)), key=lambda x: -x[1])


def _here(text: str, exs: list[dict]) -> "DEC.Known":
    """The figures of a memo, its charts' own among them. A share never proves an amount: 4.00% is not \u20ac4.0 million."""
    here = DEC.Known([text])
    for e in exs:
        for t, _w in DEC._said_in(e):
            here.put(t)
    return here


def said(words: str, here, text: str) -> list[str]:
    """What of a settled answer, a worst case or a condition the text does not hold: its figures, or most of its words."""
    gone = [t.raw for t in DEC.tokens(words) if not here.has(t) and not DEC.small(t)]
    if gone:
        return gone
    long_ = [w.lower() for w in re.findall(r"[^\W\d_]{5,}", words)]
    miss = [w for w in long_ if w[:5] not in text]
    return miss if long_ and len(miss) > 0.6 * len(long_) else []


def _abbreviations(text: str, asked: str) -> list[str]:
    """Letters standing for words the text never gives. What the person wrote themselves needs none, and a currency beside its amount is none."""
    out = []
    for m in _ABBR.finditer(text):
        a = m.group(1)
        money = re.match(r"\s?\d", text[m.end():]) or re.search(r"\d(?:[\d.,]*)(?:\s?(?:m|bn|k|million|billion|thousand))?\s?$", text[:m.start()])
        if a in out or re.search(rf"\b{a}\b", asked) or money and len(a) == 3:
            continue
        if not re.search(rf"\({a}s?\)|\b{a}s?\s*\(", text):
            out.append(a)
    return out


def faults(md: str, sheet: dict | None = None, pages: float | None = None, over: bool = False, asked: str = "") -> list[str]:
    """pages: the most it may have. over: the document as drawn has more."""
    out, exs = [], []
    blocks = [m.group(1) for m in DX.FENCE.finditer(md)]
    for b in blocks:
        got, wrong = DX.read(b, "\n".join(blocks))
        exs += got
        out += [w for w in wrong if w not in out]
    ds = REC.decisions(sheet)
    if not ds:
        return out
    secs = _sections(md)
    body = [s for s in secs if s[0] >= 2 or s[0] == 1 and s is not secs[0]]
    shown = " ".join(DEC.X.text(t) for e in exs for t in DEC.exhibit_texts(e))
    text = _plain(md)
    whole = f"{text}\n{shown}"
    here, low = _here(text, exs), whole.lower()
    top = "\n".join(t for _l, _h, t in secs[:2 + (bool(secs) and not secs[0][1])])
    first = next(iter(_tables(top)), None)
    if first is None or len(first) - 1 < len(ds):
        out.append(f"it opens without its decision{'s' if len(ds) > 1 else ''}: put a table at the top with a row for each ({'; '.join(X.text(d.get('question')) for d in ds)}): "
                   "what is recommended, why, and the worst case")
    for d in ds:
        for what, k in (("the answer settled for", "answer"), ("the worst case of", "worst")):
            if X.text(d.get(k)) and (gone := said(X.text(d[k]), here, low)):
                out.append(f"{what} \"{X.text(d.get('question'))}\" is \"{X.text(d[k])}\", and the memo does not say {', '.join(gone[:4])}")
        for c in d.get("first") or []:
            if gone := said(X.text(c), here, low):
                out.append(f"a condition is missing: \"{X.text(c)}\". It stays whatever the length")
    rtl = DEC.D._rtl({"title": text[:400]})
    named = [h for _l, h, t in body[1:] if h and len(_WORDS.findall(h)) < (3 if rtl else 4)]
    if named:
        out.append(f"these headings name a subject: {'; '.join(named[:6])}. Say what each section finds, in a short sentence with its figure where there is one")
    charts = sum(DX.drawable(e) for e in exs)
    most = 2 if pages and pages <= 1 else 4
    if not charts:
        out.append(f"it shows no chart: draw {'one or two' if most == 2 else 'two to four'} small ones that prove the decisions. {SHAPE}")
    elif charts > most:
        out.append(f"it has {charts} charts and room for {most}: keep those a decision turns on")
    for rows in _tables(md):
        if len(rows) > 9 or max(map(len, rows)) > 6:
            out.append(f"the table that starts \"{' | '.join(rows[0])[:60]}\" has {len(rows) - 1} rows and {max(map(len, rows))} columns: keep what the decision turns on, at most 8 rows and 6 columns")
    if abbr := _abbreviations(text, asked):
        out.append(f"written out the first time they are used: {', '.join(abbr[:8])}")
    if over:
        long_ = "; ".join(f"\"{h[:50]}\" {n} words" for h, n in weight(md)[:4])
        out.append(f"where the length is: {long_}. Say each point once and take out what no decision turns on, never a condition, a limit, a fee or a risk")
    return out


def note(md: str, sheet: dict | None = None, pages: float | None = None, over: bool = False, asked: str = "") -> str:
    got = faults(md, sheet, pages, over, asked)
    return "\nBefore you say it is done, put these right and save it again under the same name:\n- " + "\n- ".join(got[:9]) if got else ""
