"""The files of one piece of work read against each other: a memo, a presentation and the model behind them.

Each file was checked alone, so one slide title approved what the memo declined, one exit had three values in three files, a covenant the
model lists as an assumption was the headline of a slide, and the model's worst case was in none of them (25 December 2026). Two things
have to hold at once: every file, and every page of a short deck, can be read alone; and what they say agrees.

    check(paths, words) -> {path: [{"rule": "together:...", "message", "n"}]}       code only, on every turn that made two such files
    read(ask, paths, words, root, sheet) -> {path: [finding]} from one model call, None when it gave no usable answer; a finding (the
        shape every check returns, docs/plan/finance/shape.md) stands only when the words it quotes are in the files"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

KINDS = (".docx", ".pptx", ".xlsx", ".xlsm")
_ROW = re.compile(r"[^\w%$/.]+")


@dataclass
class Read:
    path: Path
    kind: str                                              # document, deck, model
    lines: list = field(default_factory=list)              # (where, text, is it a title)
    tables: list = field(default_factory=list)             # (where, rows of cells as they are written)
    rows: list = field(default_factory=list)               # model: (sheet, label, {header: value}, words of the row)

    def text(self) -> str:
        return "\n".join(t for _, t, _ in self.lines) + "\n" + "\n".join(" | ".join(map(str, r)) for _, t in self.tables for r in t)


def _shapes(shapes):
    for sh in shapes:
        if getattr(sh, "shape_type", None) == 6:
            yield from _shapes(sh.shapes)
        else:
            yield sh


def load(path) -> Read | None:
    p = Path(path)
    ext = p.suffix.lower()
    try:
        if ext == ".docx":
            from docx import Document

            from engines.review.doc_md import _blocks
            heads = {x.text.strip() for x in Document(str(p)).paragraphs if re.match(r"(?i)(?:heading|title)", x.style.name or "")}
            r = Read(p, "document")
            for b in _blocks(str(p)):
                if b[0] == "p" and str(b[2]).strip():
                    r.lines.append(("", str(b[2]).strip(), str(b[2]).strip() in heads))
                elif b[0] == "t":
                    r.tables.append(("", [[str(c) for c in row] for row in b[1]]))
            return r
        if ext == ".pptx":
            from pptx import Presentation
            r = Read(p, "deck")
            for i, s in enumerate(Presentation(str(p)).slides, 1):
                boxes = [x for x in _shapes(s.shapes) if x.has_text_frame and x.text_frame.text.strip()]
                own = s.shapes.title
                tall = [x for x in boxes if x.top is not None and len(x.text_frame.text.split()) >= 4]
                top = own if own is not None and own.text_frame.text.strip() else min(tall, key=lambda x: x.top, default=None)
                for x in boxes:
                    for q in x.text_frame.paragraphs:
                        if t := "".join(run.text for run in q.runs).strip():
                            r.lines.append((f"slide {i}", t, top is not None and x.shape_id == top.shape_id))
                for x in _shapes(s.shapes):
                    if getattr(x, "has_table", False) and x.has_table:
                        r.tables.append((f"slide {i}", [[c.text for c in row.cells] for row in x.table.rows]))
            return r
        if ext in (".xlsx", ".xlsm"):
            from openpyxl import load_workbook
            r = Read(p, "model")
            wb = load_workbook(str(p), data_only=True, read_only=True)
            try:
                for ws in wb.worksheets:
                    head: dict = {}
                    for row in ws.iter_rows(max_row=600, max_col=30, values_only=True):
                        cells = [(j, v) for j, v in enumerate(row) if v not in (None, "")]
                        texts = [(j, str(v)) for j, v in cells if isinstance(v, str) or isinstance(v, int) and 1990 < v < 2100]
                        if len(texts) == len(cells) and len(cells) >= 2:
                            head = {j: t.strip() for j, t in texts}
                        elif cells and isinstance(cells[0][1], str) and any(isinstance(v, (int, float)) for _, v in cells):
                            r.rows.append((ws.title, cells[0][1].strip(), {head.get(j, f"col{j}"): v for j, v in cells[1:] if isinstance(v, (int, float))
                                                                           and not isinstance(v, bool)}, [t for _, t in texts[1:]]))
                        for _, v in cells:
                            if isinstance(v, str):
                                r.lines.append((ws.title, v.strip(), False))
            finally:
                wb.close()
            return r
    except Exception:  # noqa: BLE001 - a file that does not open is told by its own check
        return None
    return None


def _fail(rule: str, message: str) -> dict:
    return {"rule": "together:" + rule, "message": message, "n": 1}


def _q(t: str, n: int = 150) -> str:
    t = " ".join(str(t).split())
    return "\u201c" + (t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + " \u2026") + "\u201d"


# ---- the decisions ------------------------------------------------------------------------------------------------------
_YES = r"buy|invest(?: in)?|participate|approve|accept|fund|lend|go ahead|proceed|back"
_NO = r"pass|decline|reject|do not (?:buy|invest|participate|approve|lend|fund|proceed)|don['\u2019]t (?:buy|invest|participate|approve|lend|fund)|stay out|walk away|not (?:buy|invest|participate|approve|lend|fund)"
_WAIT = r"hold|wait|defer|postpone"
_SAID = re.compile(rf"(?i)(?<![\w-])(?:(?P<no>{_NO})|(?P<wait>{_WAIT})|(?P<yes>{_YES}))(?![\w-])")
_SAME = (("equity", "stake", "shares", "share", "stock", "round"), ("loan", "debt", "lending", "facility", "credit", "tranche", "participation", "bond", "note"),
         ("lease", "site", "property", "building"), ("acquisition", "deal", "target", "takeover"))
_ONLY_IF = re.compile(r"(?i)\b(?:if|unless|until|only|once|when|whether|would|could|should we|versus|vs|or)\b[^.;:]{0,50}$")


def decisions(words: str, root=None) -> list[tuple[str, set[str]]]:
    """[(the line, the words of the thing decided on)] of every choice the request or its brief asks for ("Buy / Hold / Pass on the equity")."""
    from engines.review import asks as K
    out = []
    texts = [t for _, t in K.briefs(words, root)] + K._messages(words)
    for line in "\n".join(texts).splitlines():
        m = re.search(r"(?i)\b(?:buy|hold|pass|participate|approve|decline|accept|reject|invest|go|sell|lend)\s*(?:/|\bor\b)\s*[^/\n]{2,24}(?:/[^/\n]{2,24})?\bon\s+(?:the|our|this|an?)\s+([^().,;\n]{3,70})", line)
        if not m:
            continue
        about = set(re.findall(r"[a-z]{4,}", m.group(1).lower()))
        for same in _SAME:
            if about & set(same):
                about = set(same)
                break
        if about not in [a for _, a in out]:
            out.append((" ".join(line.split())[:160], about))
    return out


def verdict(line: str, about: set[str]) -> str:
    """"yes", "no" or "wait" when the line says to do so for this thing, "" when it does not say, or says it under a condition."""
    found = []
    for clause in re.split(r"[;.]\s|\s(?:and|but|while)\s", line):
        low = clause.lower()
        if not any(re.search(rf"\b{re.escape(a)}\b", low) for a in about):
            continue
        for m in _SAID.finditer(clause):
            kind = m.lastgroup
            before, after = clause[:m.start()], clause[m.end():]
            # an order ("Participate in the loan", "Equity: hold"), a recommendation or a decision, not a story about one
            order = re.fullmatch(r"(?i)\W*(?:[\w' \u2019-]{0,40}[:\u2013\u2014-]\W*|(?:we|i)?\s*(?:recommend(?:ation)?(?: is)?(?: to)?|should|propose(?: to)?|advise)\s*(?:that we\s*)?)?", before)
            if not order or _ONLY_IF.search(before) or re.match(r"(?i)\s*(?:/|or\b|through|back|rate|period|on (?:the )?cost)", after):
                continue
            if kind == "yes" and re.match(r"(?i)\s*(?:rate|er|ing)", after):
                continue
            found.append(kind)
    return found[0] if len(set(found)) == 1 else ""


def _decided(files: list[Read], words: str, root) -> dict:
    out: dict = {}
    for line, about in decisions(words, root):
        said = []                                          # (file, where, text, verdict, title)
        for f in files:
            for where, t, title in f.lines:
                if v := verdict(t, about):
                    said.append((f, where, t, v, title))
        if not said:
            continue
        # the decision is what the written document says first; without one, what most lines say
        doc = [s for s in said if s[0].kind == "document"]
        lead = (doc or said)[0]
        votes = [s[3] for s in said]
        main = lead[3] if doc else max(dict.fromkeys(votes), key=votes.count)
        src = next(s for s in said if s[3] == main)
        for f, where, t, v, _ in said:
            if v != main and {v, main} != {"no", "wait"}:
                out.setdefault(f.path, []).append(_fail("decision", f"{where + ': ' if where else ''}{_q(t)} goes against the decision in {src[0].path.name}: {_q(src[2])}. Every file gives the same decision."))
        told = {s[0].path for s in said}
        for f in files:
            if f.kind != "model" and f.path not in told and not _side(f.path):
                near = [t for _, t, _ in f.lines if any(re.search(rf"\b{a}\b", t.lower()) for a in about) and re.search(rf"(?i)\b(?:{_YES}|{_NO}|{_WAIT})\b", t)]
                if not near:
                    out.setdefault(f.path, []).append(_fail("missing", f"The request asks for this decision: {_q(line)}. {f.path.name} never gives it. Say it on the first page, with the reason."))
    return out


def _side(p: Path) -> bool:
    from engines.review.asks import beside
    return beside(re.sub(r"[_-]+", " ", p.stem))


# ---- read alone ---------------------------------------------------------------------------------------------------------
_ELSEWHERE = re.compile(r"(?i)\b(?:see|refer to|as (?:shown|set out|described|noted|discussed|explained) (?:in|on)|details? (?:are )?in|explained in)\s+(?:the |our |its )?"
                        r"(?:attached |separate |accompanying |other |previous |next |earlier |following )?(?:investment )?(?:memo(?:randum)?|deck|presentation|slides?|report|paper|model|workbook|spreadsheet)\b")
_PAGE_BEFORE = re.compile(r"(?i)\b(?:previous|next|earlier|preceding|following|other) (?:slide|page)\b|\b(?:see|on|from) (?:slide|page) \d+\b|\bas (?:we )?(?:saw|said|shown) (?:above|before|earlier)\b|\boverleaf\b")
_SOURCE = re.compile(r"(?i)^\W*(?:sources?|notes?|basis)\b")


def _alone(files: list[Read]) -> dict:
    out: dict = {}
    for f in files:
        if f.kind == "model":
            continue
        n = len({w for w, _, _ in f.lines})
        for where, t, _ in f.lines:
            if _SOURCE.match(t):
                continue
            m = len(files) > 1 and _ELSEWHERE.search(t) or f.kind == "deck" and n <= 3 and _PAGE_BEFORE.search(t)
            if m:
                out.setdefault(f.path, []).append(_fail("alone", f"{where + ': ' if where else ''}{_q(t)} sends the reader somewhere else. Say here what they need: each file"
                                                        + (" and each page" if f.kind == "deck" else "") + " is read on its own."))
                break
    return out


# ---- the figures --------------------------------------------------------------------------------------------------------
_NUM = re.compile(r"^\W*?(?P<neg>[-\u2212(])?\s*(?:US)?[$\u20ac\u00a3]?\s*(?P<v>\d[\d,]*(?:\.\d+)?)\s*(?P<u>%|x|bn|billion|m|mn|million|k|bps)?\)?\W*$", re.I)
_MULT = {"bn": 1000.0, "billion": 1000.0, "m": 1.0, "mn": 1.0, "million": 1.0, "k": 0.001}


def _num(cell: str):
    m = _NUM.match(str(cell or ""))
    if not m:
        return None
    raw = m.group("v").replace(",", "")
    return (-1 if m.group("neg") else 1) * float(raw), (m.group("u") or "").lower(), len(raw.partition(".")[2])


def _name(t: str) -> str:
    t = re.sub(r"\((?:[^()]{0,24})\)", " ", str(t).lower())
    return " ".join(w for w in _ROW.sub(" ", t).split() if w not in ("the", "of", "a", "$m", "usd", "$", "in"))


def _fits(said, x: float) -> bool:
    """The figure as written is this value, at the places it is written with, in any of the units it may be kept in."""
    v, u, places = said
    keep = [x, x * 100] if u == "%" else [x, x / 1000, x * 1000, x / 1e6, x / 1e9] if u in _MULT or not u else [x, x * 1e4]
    half = 0.51 * 10 ** -places
    if u in _MULT and _MULT[u] == 1000.0:
        keep = [x, x / 1000, x / 1e9]
    return any(abs(abs(v) - abs(k)) <= max(half, abs(k) * 0.006) for k in keep)


def _figures(files: list[Read]) -> dict:
    """A table cell with the same row and the same column as one in the model, and another value."""
    out: dict = {}
    for m in (f for f in files if f.kind == "model"):
        cells: dict = {}
        for sheet, label, vals, _ in m.rows:
            for head, v in vals.items():
                cells.setdefault((_name(label), _name(head)), []).append((sheet, v))
        for f in files:
            if f.kind == "model":
                continue
            for where, rows in f.tables:
                if len(rows) < 2:
                    continue
                head = rows[0]
                for r in rows[1:]:
                    for j in range(1, min(len(r), len(head))):
                        got, there = _num(r[j]), cells.get((_name(r[0]), _name(head[j])))
                        if not got or not there or len(_name(r[0])) < 4 or not _name(head[j]) or any(_fits(got, v) for _, v in there):
                            continue
                        sheet, v = there[0]
                        out.setdefault(f.path, []).append(_fail("figure", f"{where + ': ' if where else ''}{r[0].strip()}, {head[j].strip()}: the table says {r[j].strip()}, "
                                                                f"{m.path.name} ({sheet}) has {v:,.4g}. Use one value in every file."))
    return {k: v[:6] for k, v in out.items()}


_ASSUMED = re.compile(r"(?i)\bassum(?:ed|ption|es|ing)?\b")
_OWN_UP = re.compile(r"(?i)\b(?:assum\w+|if|scenario|case|estimate\w*|we expect|would|our view|forecast|projected|model(?:led)?)\b")
_SMALL = {"with", "from", "that", "this", "than", "each", "year", "years", "average", "rate", "total", "assumed", "assumption", "level", "minimum", "maximum"}


def _assumed(files: list[Read]) -> dict:
    """A title that rests on a figure the model lists as an assumption, without saying so."""
    out: dict = {}
    rows = [(m, s, label, v, set(re.findall(r"[a-z]{4,}", label.lower())) - _SMALL) for m in files if m.kind == "model" for s, label, vals, words in m.rows
            if _ASSUMED.search(label) or any(_ASSUMED.match(w.strip()) for w in words) for v in vals.values()]
    for f in files:
        if f.kind == "model":
            continue
        for where, t, title in f.lines:
            if not title or _OWN_UP.search(t):
                continue
            said = set(re.findall(r"[a-z]{4,}", t.lower()))
            figs = [_num(x) for x in re.findall(r"(?<![\w.])[$\u20ac\u00a3]?\d[\d,]*(?:\.\d+)?\s?(?:%|x\b|bn\b|m\b)?", t)]
            hit = next((r for r in rows if r[4] and len(r[4] & said) >= min(2, len(r[4])) and any(g and _fits(g, r[3]) for g in figs)), None)
            if hit:
                out.setdefault(f.path, []).append(_fail("assumed", f"{where + ': ' if where else ''}the title {_q(t)} tells as a fact what {hit[0].path.name} lists as an assumption "
                                                        f"({hit[2]}). Call it an assumption, or carry the title with a figure that is known."))
    return out


_WORST = re.compile(r"(?i)\b(?:worst|severe|extreme|stress(?:ed)?|bear|downside|adverse|contract (?:is )?lost|default|loss given)\b")


def _worst(files: list[Read], words: str, root) -> dict:
    """The model has a bad case and the file that recommends does not show one."""
    labels = [(m, label) for m in files if m.kind == "model" for _, label, vals, _ in m.rows if _WORST.search(label) and vals]
    labels += [(m, h) for m in files if m.kind == "model" for _, _, vals, _ in m.rows for h in vals if _WORST.search(h)]
    if not labels or not decisions(words, root):
        return {}
    out = {}
    for f in files:
        if f.kind != "model" and not _side(f.path) and not re.search(r"(?i)\b(?:worst|severe|extreme|stress(?:ed)?|bear|downside|adverse|los[est]\w*|default)\b", f.text()):
            out[f.path] = [_fail("worst", f"{labels[0][0].path.name} has a bad case ({_q(labels[0][1], 60)}) and {f.path.name} does not show one. Beside the recommendation, say what is lost in the worst case.")]
    return out


def check(paths, words: str = "", root=None) -> dict:
    files = [r for r in (load(p) for p in paths) if r]
    out: dict = {}
    parts = [_alone(files), _figures(files), _assumed(files)]
    if words:
        parts += [_decided(files, words, root), _worst(files, words, root)]
    for part in parts:
        for p, fails in part.items():
            out.setdefault(p, []).extend(fails)
    return out


# ---- one reading of the whole ---------------------------------------------------------------------------------------------
SYSTEM = """You read the files of one piece of work together, before the person who asked for it gets them: a written document, slides, a model.
Report only real faults of these kinds:
- decision: a sentence or a title goes against the decision given elsewhere.
- figure: the same quantity has two values in two places, or a figure is told with another case, year, unit or assumption than the model has beside it, or a comparison in words ("four times") does not follow from its figures.
- assumed: something the model lists as an assumption is told as a fact, or as a term somebody agreed.
- worst: the recommendation leaves out the worst case the model has, or shows a milder one as if it were the worst.
- unanswered: a task or a decision that was asked for and that no file answers.
- alone: a file or a slide that cannot be understood without another one, or an abbreviation nobody explains in that file.
Rounding is no fault. Style is no fault. What you would have done differently is no fault.
Return JSON: {"problems": [{"kind": str, "file": the file to change, "quote": the exact words in that file, copied letter for letter, "against": the exact words or the row in the other file
or the brief that shows it, copied letter for letter (for unanswered: the words that ask for it, and "quote" is empty), "against_file": its name, "fix": one sentence: what it has to say, with the right figure}]}. At most 8, the most harmful first. None: {"problems": []}."""


def _digest(f: Read, most: int) -> str:
    if f.kind == "model":
        lines = [f"[{s}] {label}: " + "; ".join(f"{h if not h.startswith('col') else ''} {v:.6g}".strip() for h, v in vals.items()) + (f" ({'; '.join(w)[:120]})" if w else "")
                 for s, label, vals, w in f.rows]
    else:
        lines = [(f"[{w}] " if w else "") + ("TITLE: " if t_ else "") + t for w, t, t_ in f.lines] + [(f"[{w}] " if w else "") + "TABLE: " + " | ".join(r) for w, rows in f.tables for r in rows]
    out, n = [], 0
    for x in lines:
        n += len(x) + 1
        if n > most:
            out.append("(the rest is left out)")
            break
        out.append(x)
    return "\n".join(out)


def _plain(t: str) -> str:
    return re.sub(r"\W+", " ", str(t).lower()).strip()


_SHEET = {"files": ("kind", "what", "limit", "unit", "reader"), "decisions": ("question", "options", "answer", "reasons", "worst", "first"),
          "tasks": ("what", "done_in"), "terms": ("what", "value"), "assumed": ("what", "value", "why")}
_NEEDS = {"decision": (1, 1), "figure": (1, 1), "assumed": (1, 1), "worst": (1, 1), "unanswered": (0, 1), "alone": (1, 0)}     # quote, against


def _asked_for(sheet) -> str:
    """The job sheet (engines/review/job.py) as the reader needs it: what was asked for and settled, without what fell away."""
    out = []
    for part, keys in _SHEET.items():
        for x in (sheet or {}).get(part) or []:
            got = "; ".join(f"{k}: {', '.join(map(str, v)) if isinstance(v, list) else v}" for k in keys if (v := x.get(k)) not in (None, "", []))
            if got:
                out.append(f"[{part}] {got}")
    return "\n".join(out)[:6000]


def _where(f: Read, quote: str) -> str:
    return next((w for w, t, _ in f.lines if quote and quote in _plain(t)), "")


def read(ask, paths, words: str = "", root=None, sheet: dict | None = None) -> dict | None:
    """ask(system, user) -> the model's answer as text. All the files with the job sheet in one call. None: no usable answer, so nobody
    may say that the files were read. A finding is kept only when each word it quotes is in the file, or the request, it names."""
    from engines.review import asks as K
    files = [r for r in (load(p) for p in paths) if r]
    if len(files) < 2:
        return None
    asked = K._messages(words)[0][:2000] if words else ""
    brief = "\n\n".join(f"=== the brief: {n} ===\n{t[:6000]}" for n, t in K.briefs(words, root))
    settled = _asked_for(sheet)
    user = (f"The person asked:\n{asked}\n\n{brief}\n\n" + (f"=== what was asked for and settled ===\n{settled}\n\n" if settled else "")
            + "\n\n".join(f"=== {f.path.name} ({f.kind}) ===\n{_digest(f, 16000 if f.kind == 'model' else 12000)}" for f in files))
    try:
        problems = json.loads(re.search(r"\{.*\}", str(ask(SYSTEM, user) or ""), re.S).group(0))["problems"]
    except (AttributeError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(problems, list):
        return None
    by = {f.path.name: f for f in files}
    whole = {n: _plain(f.text() if f.kind != "model" else _digest(f, 10 ** 7)) for n, f in by.items()}
    all_ = " ".join([*whole.values(), _plain(asked), _plain(brief), _plain(settled)])
    out: dict = {}
    for p in problems[:8]:
        if not isinstance(p, dict) or p.get("file") not in by or str(p.get("kind")) not in _NEEDS:
            continue
        kind, f = str(p["kind"]), by[p["file"]]
        quote, against = _plain(p.get("quote")), _plain(p.get("against"))
        need_quote, need_against = _NEEDS[kind]
        if (need_quote or quote) and (len(quote) < 6 or quote not in whole[f.path.name]):
            continue                                       # words that are not there: nothing to correct
        if (need_against or against) and (len(against) < 3 or against not in all_):
            continue
        said, other = " ".join(str(p.get("quote") or "").split()), " ".join(str(p.get("against") or "").split())
        should = " ".join(str(p.get("fix") or "").split())[:300]
        why = f"Against it, in {str(p.get('against_file') or 'the request')[:80]}: {_q(other, 160)}." if against else ""
        out.setdefault(f.path, []).append(dict(
            _fail(kind, " ".join(x for x in (_q(said, 200) + "." if quote else "", why, should) if x)),
            file=f.path.name, where=_where(f, quote), said=said, should=should, why=why, scope="content"))
    return out
